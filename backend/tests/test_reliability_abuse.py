import ssl
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.deps import get_db
from app.core.config import settings
from app.core.mfa import totp_code
from app.core.security import hash_password
from app.db.base import Base
from app.main import app
from app.models import AdminUser


@pytest.fixture
def client_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[tuple[TestClient, sessionmaker], None, None]:
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    Base.metadata.create_all(bind=engine)

    def override():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override
    with Session() as db:
        db.add(AdminUser(email="admin@example.com",
                         password_hash=hash_password("a-very-strong-test-password")))
        db.commit()
    try:
        with TestClient(app) as client:
            yield client, Session
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def _session(client):
    response = client.post("/api/v1/public/agent/session", json={"language": "en"})
    assert response.status_code == 200, response.text
    return response.json()["session_token"]


def _message(client, token, content, client_message_id=None):
    payload = {"session_token": token, "content": content}
    if client_message_id:
        payload["client_message_id"] = client_message_id
    return client.post("/api/v1/public/agent/message", json=payload)


def test_smtp_outbox_retries_outside_request_and_claims_once(client_db, monkeypatch):
    client, Session = client_db
    from app.models import NotificationOutbox
    from app.services import notifications

    monkeypatch.setattr(settings, "smtp_host", "smtp.invalid.example")
    monkeypatch.setattr(settings, "notify_email_to", "owner@example.com")
    calls = []

    def boom(*args, **kwargs):
        calls.append(1)
        raise OSError("unreachable")

    monkeypatch.setattr(notifications.smtplib, "SMTP", boom)
    response = client.post("/api/v1/public/contact", json={
        "name": "Visitor", "email": "visitor@example.com", "subject": "Hello",
        "message": "Please contact me about a project.",
    })
    assert response.status_code == 200, response.text
    assert calls == []  # SMTP is not attempted inside the public request.

    with Session() as db:
        row = db.query(NotificationOutbox).one()
        assert row.status == "pending" and row.attempts == 0
        result = notifications.process_outbox_once(db)
        assert result["attempted"] == 1 and calls == [1]
        db.refresh(row)
        assert row.status == "pending" and row.attempts == 1
        assert row.next_attempt_at is not None
        # Backoff: an immediate second pass does not retry the same row.
        assert notifications.process_outbox_once(db)["attempted"] == 0
        assert calls == [1]

        # A fresh claim by another worker cannot be sent by this worker.
        row.next_attempt_at = datetime.now(UTC) - timedelta(seconds=1)
        row.status = "processing"
        row.locked_at = datetime.now(UTC)
        row.lock_token = "other-worker"
        db.commit()
        assert notifications.process_outbox_once(db)["attempted"] == 0
        assert calls == [1]

        # Once due and unclaimed, a working SMTP server sends it once.
        row.status = "pending"
        row.lock_token = None
        row.locked_at = None
        db.commit()

        class FakeSMTP:
            def __init__(self, *args, **kwargs):
                calls.append(2)
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
            def connect(self, host, port):
                pass
            def starttls(self, context=None):
                assert context is not None and context.verify_mode == ssl.CERT_REQUIRED
            def login(self, *args):
                pass
            def send_message(self, msg):
                calls.append(msg["Subject"])

        monkeypatch.setattr(notifications.smtplib, "SMTP", FakeSMTP)
        assert notifications.process_outbox_once(db)["sent"] == 1
        db.refresh(row)
        assert row.status == "sent" and row.body == ""


def test_duplicate_client_message_id_returns_stored_reply(client_db, monkeypatch):
    client, Session = client_db
    from app.models import AgentMessage, NotificationOutbox
    monkeypatch.setattr(settings, "smtp_host", "smtp.invalid.example")
    monkeypatch.setattr(settings, "notify_email_to", "owner@example.com")
    token = _session(client)
    first = _message(client, token, "What are your services?", "client-msg-1")
    second = _message(client, token, "What are your services?", "client-msg-1")
    assert first.status_code == second.status_code == 200
    assert second.json()["visitor_message_id"] == first.json()["visitor_message_id"]
    assert second.json()["reply_message_id"] == first.json()["reply_message_id"]
    assert second.json()["reply"] == first.json()["reply"]
    with Session() as db:
        assert db.query(AgentMessage).filter(AgentMessage.role == "visitor").count() == 1
        assert db.query(NotificationOutbox).count() == 1


def test_agent_message_ip_and_session_limits(client_db, monkeypatch):
    client, _Session = client_db
    monkeypatch.setattr(settings, "agent_message_session_limit", 2, raising=False)
    monkeypatch.setattr(settings, "agent_message_session_window_seconds", 60, raising=False)
    monkeypatch.setattr(settings, "agent_message_ip_limit", 100, raising=False)
    token = _session(client)
    assert _message(client, token, "one").status_code == 200
    assert _message(client, token, "two").status_code == 200
    assert _message(client, token, "three").status_code == 429

    monkeypatch.setattr(settings, "agent_message_session_limit", 100)
    monkeypatch.setattr(settings, "agent_message_ip_limit", 2)
    monkeypatch.setattr(settings, "agent_message_ip_window_seconds", 3600, raising=False)
    other = _session(client)
    assert _message(client, other, "four").status_code == 429


def test_daily_llm_cap_and_timeout_below_client(client_db, monkeypatch):
    client, _Session = client_db
    from app.services import agent_brain
    calls = []
    monkeypatch.setattr(settings, "agent_llm_enabled", True)
    monkeypatch.setattr(settings, "agent_llm_api_key", "test-key")
    monkeypatch.setattr(settings, "agent_llm_model", "test-model")
    monkeypatch.setattr(settings, "agent_llm_daily_call_cap", 1, raising=False)
    monkeypatch.setattr(agent_brain, "_provider_reply",
                        lambda messages: calls.append(messages) or "Provider answer about services.")
    assert settings.agent_llm_timeout_seconds < 15
    token = _session(client)
    first = _message(client, token, "Tell me about your services")
    second = _message(client, token, "Tell me more about your services")
    assert first.status_code == second.status_code == 200
    assert "Provider answer" in first.json()["reply"]
    assert "Provider answer" not in second.json()["reply"]
    assert len(calls) == 1


def test_new_visitor_email_throttle(client_db, monkeypatch):
    client, Session = client_db
    from app.models import NotificationOutbox
    monkeypatch.setattr(settings, "smtp_host", "smtp.invalid.example")
    monkeypatch.setattr(settings, "notify_email_to", "owner@example.com")
    monkeypatch.setattr(settings, "agent_new_visitor_email_limit", 1, raising=False)
    monkeypatch.setattr(settings, "agent_new_visitor_email_window_seconds", 3600, raising=False)
    for _ in range(2):
        token = _session(client)
        assert _message(client, token, "Hello").status_code == 200
    with Session() as db:
        assert db.query(NotificationOutbox).count() == 1


def test_totp_replay_rejected(client_db):
    client, _Session = client_db
    login = client.post("/api/v1/auth/login", json={
        "email": "admin@example.com", "password": "a-very-strong-test-password"})
    assert login.status_code == 200
    client.headers["X-CSRF-Protection"] = "1"
    setup = client.post("/api/v1/auth/mfa/setup")
    secret = setup.json()["secret"]
    code = totp_code(secret)
    assert client.post("/api/v1/auth/mfa/enable", json={"code": code}).status_code == 200
    client.cookies.clear()
    replay = client.post("/api/v1/auth/login", json={
        "email": "admin@example.com", "password": "a-very-strong-test-password",
        "totp_code": code})
    assert replay.status_code == 401
    import time
    next_code = totp_code(secret, at=time.time() + 30)
    ok = client.post("/api/v1/auth/login", json={
        "email": "admin@example.com", "password": "a-very-strong-test-password",
        "totp_code": next_code})
    assert ok.status_code == 200, ok.text
    client.cookies.clear()
    assert client.post("/api/v1/auth/login", json={
        "email": "admin@example.com", "password": "a-very-strong-test-password",
        "totp_code": next_code}).status_code == 401


def test_email_failures_delay_but_do_not_hard_lock_owner(client_db, monkeypatch):
    client, Session = client_db
    import hashlib
    import hmac

    from app.api import auth as auth_api
    from app.models import RateLimitHit
    delays = []
    monkeypatch.setattr(auth_api.time, "sleep", lambda seconds: delays.append(seconds), raising=False)
    email_hash = hmac.new(settings.secret_key.encode(), b"admin@example.com",
                          hashlib.sha256).hexdigest()
    with Session() as db:
        for _ in range(10):
            db.add(RateLimitHit(scope="admin_login_email", key_hash=email_hash))
        db.commit()
    response = client.post("/api/v1/auth/login", json={
        "email": "admin@example.com", "password": "a-very-strong-test-password"})
    assert response.status_code == 200, response.text
    assert delays and delays[0] > 0


def test_hard_lockout_is_ip_plus_email(client_db, monkeypatch):
    client, _Session = client_db
    from app.api import auth as auth_api
    monkeypatch.setattr(auth_api.time, "sleep", lambda seconds: None, raising=False)
    for _ in range(10):
        response = client.post("/api/v1/auth/login", json={
            "email": "admin@example.com", "password": "wrong-password"})
        assert response.status_code == 401
    blocked = client.post("/api/v1/auth/login", json={
        "email": "admin@example.com", "password": "a-very-strong-test-password"})
    assert blocked.status_code == 429
