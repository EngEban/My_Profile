from collections.abc import Generator
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.deps import get_db
from app.core.config import settings
from app.core.security import hash_password
from app.db.base import Base
from app.main import app
from app.models import (AdminUser, AgentLead, AgentMessage, AgentSession, Article,
                        ContactMessage, ContentRevision, Project)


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


def _auth(client):
    response = client.post("/api/v1/auth/login", json={
        "email": "admin@example.com", "password": "a-very-strong-test-password"})
    assert response.status_code == 200, response.text
    return {"X-CSRF-Protection": "1"}


def test_sitemap_and_feed_exclude_soft_deleted(client_db):
    client, Session = client_db
    now = datetime.now(timezone.utc)
    with Session() as db:
        db.add_all([
            Article(slug="live-post", title="Live", status="published",
                    seo_title="Live", seo_description="Live"),
            Article(slug="deleted-post", title="Deleted", status="published",
                    seo_title="Deleted", seo_description="Deleted", deleted_at=now),
            Project(slug="deleted-project", title="Deleted project", status="published",
                    seo_title="Deleted", seo_description="Deleted", deleted_at=now),
        ])
        db.commit()
    sitemap = client.get("/sitemap.xml").text
    feed = client.get("/feed.xml").text
    assert "live-post" in sitemap and "live-post" in feed
    assert "deleted-post" not in sitemap and "deleted-post" not in feed
    assert "deleted-project" not in sitemap


def test_dashboard_excludes_soft_deleted(client_db):
    client, Session = client_db
    now = datetime.now(timezone.utc)
    with Session() as db:
        db.add_all([
            Project(slug="live", title="Live", status="published",
                    seo_title="Live", seo_description="Live"),
            Project(slug="gone", title="Gone", status="published", deleted_at=now,
                    cover_media_id=None, contribution="x", results="y",
                    seo_title="", seo_description=""),
            Article(slug="gone-post", title="Gone post", status="published", deleted_at=now),
            ContactMessage(name="A", email="a@example.com", message="hi", status="unread"),
            ContactMessage(name="B", email="b@example.com", message="hi", status="unread",
                           deleted_at=now),
        ])
        db.commit()
    data = client.get("/api/v1/admin/dashboard", headers=_auth(client)).json()
    assert data["counts"]["projects"] == 1
    assert data["counts"]["published_projects"] == 1
    assert data["counts"]["articles"] == 0
    assert data["counts"]["messages"] == 1
    assert data["counts"]["unread_messages"] == 1
    assert [p["slug"] for p in data["recent_projects"]] == ["live"]
    assert data["recent_articles"] == []
    checks = {c["key"]: c["complete"] for c in data["profile_completion"]["checks"]}
    assert checks["seo_metadata"] is True  # deleted rows must not break SEO check
    assert checks["case_study"] is False  # deleted case study must not complete it


def test_contact_message_delete_creates_no_revision_and_restore_works(client_db):
    client, Session = client_db
    headers = _auth(client)
    with Session() as db:
        message = ContactMessage(name="Private Name", email="private@example.com",
                                 subject="Secret", message="private body")
        db.add(message)
        db.commit()
        message_id = message.id
    assert client.delete(f"/api/v1/admin/messages/{message_id}", headers=headers).status_code == 200
    with Session() as db:
        revisions = db.query(ContentRevision).filter(
            ContentRevision.entity_type == "message").all()
        assert revisions == []
        assert db.get(ContactMessage, message_id).deleted_at is not None
    restored = client.post(f"/api/v1/admin/messages/{message_id}/restore", headers=headers)
    assert restored.status_code == 200, restored.text
    with Session() as db:
        assert db.get(ContactMessage, message_id).deleted_at is None
        assert db.query(ContentRevision).filter(
            ContentRevision.entity_type == "message").count() == 0


def test_retention_purges_and_keeps_accepted_leads(client_db, monkeypatch):
    client, Session = client_db
    from app.services.retention import run_retention

    monkeypatch.setattr(settings, "deleted_message_retention_days", 30)
    monkeypatch.setattr(settings, "contact_retention_days", 365)
    monkeypatch.setattr(settings, "agent_retention_days", 365)
    now = datetime.now(timezone.utc)
    old = now - timedelta(days=400)
    with Session() as db:
        db.add_all([
            ContactMessage(name="OldDeleted", email="old@example.com", message="x",
                           created_at=now - timedelta(days=40),
                           deleted_at=now - timedelta(days=31)),
            ContactMessage(name="RecentDeleted", email="recent@example.com", message="x",
                           created_at=now - timedelta(days=10),
                           deleted_at=now - timedelta(days=2)),
            ContentRevision(entity_type="message", entity_id=999, action="before_delete",
                            snapshot={"name": "Legacy", "email": "legacy@example.com"}),
        ])
        session = AgentSession(token_hash="old-session", created_at=old, updated_at=old)
        db.add(session)
        db.flush()
        db.add_all([
            AgentMessage(session_id=session.id, role="visitor", content="hello",
                         created_at=old),
            AgentLead(session_id=session.id, name="Accepted", status="accepted"),
            AgentLead(session_id=session.id, name="Rejected", status="rejected"),
        ])
        db.commit()
        session_id = session.id

    with Session() as db:
        counts = run_retention(db, now=now)
    assert counts["deleted_messages"] == 1
    with Session() as db:
        names = {m.name for m in db.query(ContactMessage).all()}
        assert names == {"RecentDeleted"}
        assert db.query(ContentRevision).filter(
            ContentRevision.entity_type == "message").count() == 0
        assert db.get(AgentSession, session_id) is None
        assert db.query(AgentMessage).count() == 0
        leads = db.query(AgentLead).all()
        assert len(leads) == 1
        assert leads[0].name == "Accepted" and leads[0].session_id is None


def test_retention_claim_is_once_per_day(client_db):
    client, Session = client_db
    from app.services.retention import claim_retention_run

    now = datetime.now(timezone.utc)
    with Session() as db:
        assert claim_retention_run(db, now=now) is True
    with Session() as db:
        assert claim_retention_run(db, now=now + timedelta(hours=1)) is False
    with Session() as db:
        assert claim_retention_run(db, now=now + timedelta(days=1, minutes=1)) is True
