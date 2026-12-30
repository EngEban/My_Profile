"""External review findings 1-6: SMTP control/TLS/SSRF, provider fallback."""
import smtplib
from unittest import mock

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core import netguard
from app.core.config import settings
from app.db.base import Base
from app.models import AgentProvider, NotificationSettings
from app.services import agent_control, agent_providers, notifications


@pytest.fixture
def db(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False},
                           poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine)()
    monkeypatch.setattr(settings, "agent_secrets_key", "k" * 40)
    monkeypatch.setattr(settings, "smtp_host", "smtp.gmail.com")
    monkeypatch.setattr(settings, "smtp_port", 587)
    monkeypatch.setattr(settings, "smtp_username", "owner@gmail.com")
    monkeypatch.setattr(settings, "smtp_password", "app-password")
    monkeypatch.setattr(settings, "smtp_from", "owner@gmail.com")
    monkeypatch.setattr(settings, "notify_email_to", "owner@gmail.com")
    monkeypatch.setattr(settings, "smtp_use_tls", True)
    yield session
    session.close()
    engine.dispose()


def test_seed_encrypts_env_smtp_password(db):
    row = agent_control.get_notification_row(db)
    assert row.smtp_password_encrypted
    assert "app-password" not in row.smtp_password_encrypted
    config = notifications._smtp_config(db)
    assert config["password"] == "app-password"


def test_dashboard_disable_overrides_env(db):
    row = agent_control.get_notification_row(db)
    row.enabled = False
    row.owner_configured = True
    db.commit()
    agent_control.invalidate_snapshot()
    assert notifications._smtp_config(db) is None


def test_env_fallback_when_not_owner_configured(db, monkeypatch):
    row = agent_control.get_notification_row(db)
    row.smtp_host = ""
    row.smtp_password_encrypted = None
    db.commit()
    agent_control.invalidate_snapshot()
    config = notifications._smtp_config(db)
    assert config["host"] == "smtp.gmail.com"
    assert config["password"] == "app-password"


def _config(**over):
    base = {"host": "smtp.gmail.com", "port": 587, "username": "u",
            "password": "p", "from": "u@x.com", "to": "o@x.com",
            "use_tls": True}
    base.update(over)
    return base


def test_port_465_uses_implicit_tls(monkeypatch):
    monkeypatch.setattr(netguard, "resolve_host_ips", lambda h: ["142.250.1.1"])
    with mock.patch.object(notifications.smtplib, "SMTP_SSL") as ssl_cls, \
            mock.patch.object(notifications.smtplib, "SMTP") as plain_cls:
        notifications._send_email("o@x.com", "s", "b",
                                  config=_config(port=465, use_tls=False),
                                  message_id="<outbox-1@portfolio>")
    assert ssl_cls.called and not plain_cls.called
    sent = ssl_cls.return_value.__enter__.return_value.send_message.call_args[0][0]
    assert sent["Message-ID"] == "<outbox-1@portfolio>"


def test_auth_without_tls_refused(monkeypatch):
    monkeypatch.setattr(netguard, "resolve_host_ips", lambda h: ["142.250.1.1"])
    with pytest.raises(RuntimeError, match="AUTH without TLS"):
        notifications._send_email("o@x.com", "s", "b",
                                  config=_config(use_tls=False))


def test_smtp_private_host_blocked_at_send():
    with pytest.raises(netguard.BlockedHostError):
        notifications._send_email("o@x.com", "s", "b",
                                  config=_config(host="10.0.0.5"))


def test_netguard_dns_to_private_blocked(monkeypatch):
    monkeypatch.setattr(netguard, "resolve_host_ips", lambda h: ["10.1.2.3"])
    with pytest.raises(netguard.BlockedHostError):
        netguard.assert_public_host("evil.example.com")
    monkeypatch.setattr(netguard, "resolve_host_ips",
                        lambda h: ["93.184.216.34", "127.0.0.1"])
    with pytest.raises(netguard.BlockedHostError):
        netguard.assert_public_host("mixed.example.com")
    monkeypatch.setattr(netguard, "resolve_host_ips", lambda h: ["93.184.216.34"])
    netguard.assert_public_host("api.groq.com")


def test_provider_host_dns_rebinding_blocked(monkeypatch):
    monkeypatch.setattr(netguard, "resolve_host_ips", lambda h: ["169.254.169.254"])
    provider = agent_providers.ProviderConfig(
        id=1, name="x", base_url="https://evil.example.com/v1",
        model="m", api_key="k", daily_cap=10)
    with pytest.raises(netguard.BlockedHostError):
        agent_providers._validated_provider_ips(provider)
    assert agent_providers.test_connection(provider)["ok"] is False


def test_env_provider_not_used_when_dashboard_rows_disabled(db, monkeypatch):
    monkeypatch.setattr(settings, "agent_llm_enabled", True)
    monkeypatch.setattr(settings, "agent_llm_api_key", "env-key")
    monkeypatch.setattr(settings, "agent_llm_model", "env-model")
    assert len(agent_providers.load_chain(db)) == 1  # no rows: env ok
    db.add(AgentProvider(name="Groq", preset="groq",
                         base_url="https://api.groq.com/openai/v1",
                         model="m", enabled=False))
    db.commit()
    assert agent_providers.load_chain(db) == []  # disabled row blocks env


def test_smtp_host_literal_private_rejected_at_save(db):
    from fastapi import HTTPException
    with pytest.raises(HTTPException):
        agent_control._validate_smtp_host("127.0.0.1", 587)
    assert isinstance(NotificationSettings(), NotificationSettings)
    assert smtplib.SMTP_SSL is not None
