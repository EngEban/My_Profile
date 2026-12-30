"""External review findings 10-13: tokens, revisions, retention."""
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.db.base import Base
from app.models import (
    AgentControlRevision,
    AgentProvider,
    AgentProviderUsage,
    NotificationOutbox,
)
from app.schemas.agent_control import NotificationSettingsInput, ProviderInput
from app.services import agent_control, agent_providers, retention


@pytest.fixture
def db(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False},
                           poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine)()
    monkeypatch.setattr(settings, "agent_secrets_key", "k" * 40)
    yield session
    session.close()
    engine.dispose()


def test_record_provider_tokens_atomic(db):
    provider = AgentProvider(name="Groq", base_url="https://api.groq.com/openai/v1",
                             model="m")
    db.add(provider); db.commit()  # noqa: E702
    assert agent_providers.reserve_provider_call(db, provider.id, 10)
    agent_providers.record_provider_tokens(db, provider.id, 123)
    agent_providers.record_provider_tokens(db, provider.id, 7)
    usage = db.get(AgentProviderUsage,
                   (provider.id, datetime.now(UTC).date().isoformat()))
    assert usage.calls == 1 and usage.total_tokens == 130


def test_provider_revisions_recorded_without_secrets(db):
    created = agent_control.create_provider(db, ProviderInput(
        name="Groq", preset="groq", base_url="https://api.groq.com/openai/v1",
        model="m", api_key="gsk_top_secret"))
    agent_control.update_provider(db, created["id"], ProviderInput(
        name="Groq2", preset="groq", base_url="https://api.groq.com/openai/v1",
        model="m2"))
    agent_control.delete_provider(db, created["id"])
    listing = agent_control.list_revisions(db, page=1, page_size=10)
    sections = [item["section"] for item in listing["items"]]
    assert sections == ["provider_deleted", "provider_updated", "provider_created"]
    assert "gsk_top_secret" not in str(listing)
    with pytest.raises(Exception):
        agent_control.restore_revision(db, listing["items"][0]["id"])


def test_notification_revision_restore(db):
    agent_control.update_notifications(db, NotificationSettingsInput(
        enabled=True, smtp_host="smtp.gmail.com", smtp_port=587,
        smtp_username="o@gmail.com", smtp_password="app-pw",
        notify_email_to="o@gmail.com"))
    agent_control.update_notifications(db, NotificationSettingsInput(
        enabled=False, smtp_host="smtp.gmail.com", smtp_port=587,
        notify_email_to="o@gmail.com"))
    listing = agent_control.list_revisions(db)
    notif_revs = [i for i in listing["items"] if i["section"] == "notifications"]
    assert notif_revs and "app-pw" not in str(notif_revs)
    # Newest revision snapshot is the enabled=true state before disabling.
    result = agent_control.restore_revision(db, notif_revs[0]["id"])
    assert result["notifications"]["enabled"] is True
    # Stored password survived restore (never in snapshot).
    assert result["notifications"]["has_smtp_password"] is True


def test_retention_provider_usage_revisions_pending_outbox(db):
    now = datetime.now(UTC)
    provider = AgentProvider(name="x", base_url="https://x.example.com", model="m")
    db.add(provider); db.commit()  # noqa: E702
    old_day = (now - timedelta(days=200)).date().isoformat()
    db.add(AgentProviderUsage(provider_id=provider.id, day=old_day, calls=1))
    db.add(AgentControlRevision(
        section="settings", snapshot={},
        created_at=now - timedelta(days=400)))
    db.add(NotificationOutbox(
        kind="owner", recipient="o@x.com", subject="s",
        body="visitor secret text", reply_to="v@x.com", status="pending",
        created_at=now - timedelta(days=30),
        next_attempt_at=now - timedelta(days=30)))
    db.commit()
    counts = retention.run_retention(db, now=now)
    assert counts["agent_provider_usage"] == 1
    assert counts["agent_control_revisions"] == 1
    assert counts["notification_outbox_expired"] == 1
    row = db.query(NotificationOutbox).one()
    assert row.status == "failed" and row.body == "" and row.reply_to is None
