"""Regression tests for the 2026-12-31 live admin QA findings."""
from collections.abc import Generator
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
from app.models import AdminUser, Profile
from app.services import agent_admin
from app.services.agent_intake import commitment_reply
from app.services.content import get_or_create_profile, serialize_public


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient, None, None]:
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False},
                           poolclass=StaticPool)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    Base.metadata.create_all(bind=engine)

    def override_get_db():
        db = factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with factory() as db:
        db.add(AdminUser(email="admin@example.com",
                         password_hash=hash_password("a-very-strong-test-password")))
        db.commit()
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def _login(client):
    r = client.post("/api/v1/auth/login",
                    json={"email": "admin@example.com",
                          "password": "a-very-strong-test-password"})
    assert r.status_code == 200, r.text
    client.headers["X-CSRF-Protection"] = "1"


def test_list_sessions_sql_has_no_bare_group_by():
    """Postgres rejects the old GROUP BY (unread_count not grouped);
    SQLite masked it. The joins are 1:1, so no GROUP BY is needed."""
    import inspect
    source = inspect.getsource(agent_admin.list_sessions)
    assert "group_by(AgentSession.id" not in source


def test_providers_list_reports_secrets_configured(client):
    _login(client)
    r = client.get("/api/v1/admin/agent/control/providers")
    assert r.status_code == 200, r.text
    assert "secrets_configured" in r.json()
    n = client.get("/api/v1/admin/agent/control/notifications")
    assert n.json()["secrets_configured"] == r.json()["secrets_configured"]


def test_dashboard_counts_and_readiness(client):
    _login(client)
    r = client.get("/api/v1/admin/dashboard")
    assert r.status_code == 200, r.text
    counts = r.json()["counts"]
    for key in ("skills", "experience", "education", "certifications",
                "archived_projects", "archived_articles",
                "agent_leads", "agent_sessions"):
        assert key in counts, key
    checks = {c["key"]: c for c in r.json()["profile_completion"]["checks"]}
    assert "email or social" in checks["contact"]["label"]
    assert "(0/0)" in checks["seo_metadata"]["label"]


def test_profile_defaults_seeded_and_public(client):
    r = client.get("/api/v1/public/profile")
    assert r.status_code == 200, r.text
    assert r.json()["display_name"] == "Eban Tbail"
    assert r.json()["display_name_ar"] == "إيبان طبيل"
    _login(client)
    admin_profile = client.get("/api/v1/admin/profile").json()
    assert admin_profile["display_name"] == "Eban Tbail"
    assert admin_profile["professional_title"] == "Software & AI Engineer"


def test_empty_profile_row_backfilled():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False},
                           poolclass=StaticPool)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    db.add(Profile())
    db.commit()
    profile = get_or_create_profile(db)
    assert profile.display_name == "Eban Tbail"
    public = serialize_public(profile, db)
    assert public["headline_ar"]


def test_commitment_replies_vary_by_category():
    price = commitment_reply("en", "How much does it cost?")
    deadline = commitment_reply("en", "What is the deadline?")
    accept = commitment_reply("en", "Will you accept my project?")
    assert len({price, deadline, accept}) == 3
    for reply in (price, deadline, accept):
        assert "Eban" in reply
    ar_price = commitment_reply("ar", "بكم المشروع؟")
    ar_deadline = commitment_reply("ar", "متى موعد التسليم؟")
    assert ar_price != ar_deadline
    assert commitment_reply("en")  # generic sanitize form still works


def test_arabic_question_during_intake_answered_in_arabic(client):
    session = client.post("/api/v1/public/agent/session",
                          json={"language": "en"}).json()
    token = session["session_token"]
    r = client.post("/api/v1/public/agent/message", json={
        "session_token": token, "content": "I want to request a project"})
    assert r.status_code == 200, r.text
    r = client.post("/api/v1/public/agent/message", json={
        "session_token": token,
        "content": "مرحبًا، ما هي خبرة إيبان في تطوير الويب؟"})
    assert r.status_code == 200, r.text
    reply = r.json()["reply"] or ""
    assert any("\u0600" <= ch <= "\u06ff" for ch in reply), reply
    assert "I don't have a published answer" not in reply


def test_delete_endpoints_work(client):
    _login(client)
    created = client.post("/api/v1/admin/skills", json={"name": "TEST-DELETE-ME"})
    assert created.status_code in (200, 201), created.text
    skill_id = created.json()["id"]
    deleted = client.delete(f"/api/v1/admin/skills/{skill_id}")
    assert deleted.status_code == 200, deleted.text
    listed = client.get("/api/v1/admin/skills").json()
    assert all(item["id"] != skill_id for item in listed["items"])
