"""Batch 5 (final) regression checks: backend/infra Priority-2 items.

N+1 public media, retention coverage, malformed LLM output, slug/lead/
conversation races, notification loss, cache headers, profile
singleton, partial settings merge, and the infra/documentation fixes.
"""

import json
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.deps import get_db
from app.core.config import settings
from app.core.security import hash_password
from app.db.base import Base
from app.main import app
from app.models import (
    AdminUser,
    AgentLead,
    AgentLlmUsage,
    AgentMessage,
    AgentSession,
    ContentRevision,
    MediaAsset,
    NotificationOutbox,
    Profile,
    Project,
    RateLimitHit,
    RetentionState,
)

ROOT = Path(__file__).resolve().parents[2]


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


def _media(db, name):
    asset = MediaAsset(filename=name, stored_name=name, url=f"/uploads/{name}",
                       mime_type="image/png", size_bytes=10)
    db.add(asset)
    db.flush()
    return asset


# --- 1. N+1 media + public DTO honesty ------------------------------------

def test_public_list_batches_media_and_hides_internal_fields(client_db):
    client, Session = client_db
    with Session() as db:
        for i in range(5):
            cover = _media(db, f"cover{i}.png")
            db.add(Project(slug=f"p{i}", title=f"P{i}", status="published",
                           cover_media_id=cover.id, media_ids=[cover.id],
                           seo_title="seo", sort_order=i))
        db.commit()

    statements = []
    engine = Session.kw["bind"]

    def count(conn, cursor, statement, parameters, context, executemany):
        if "media_assets" in statement:
            statements.append(statement)

    event.listen(engine, "before_cursor_execute", count)
    try:
        response = client.get("/api/v1/public/projects")
    finally:
        event.remove(engine, "before_cursor_execute", count)
    assert response.status_code == 200, response.text
    items = response.json()["items"]
    assert len(items) == 5
    assert all(item["cover_media"] for item in items)
    # One batched media query for the whole list, not one per row.
    assert len(statements) == 1, statements
    for item in items:
        for hidden in ("status", "sort_order", "media_ids", "cover_media_id",
                       "seo_title", "seo_description"):
            assert hidden not in item, hidden
    detail = client.get("/api/v1/public/projects/p0")
    assert detail.status_code == 200
    body = detail.json()
    assert body["seo_title"] == "seo"  # detail pages consume SEO fields
    assert "status" not in body and "media_ids" not in body
    assert "cover_media_id" not in body and body["gallery_media"]


# --- 2. Retention coverage -------------------------------------------------

def test_retention_purges_operational_rows_and_caps_revisions(client_db, monkeypatch):
    _client, Session = client_db
    from app.services.retention import run_retention

    monkeypatch.setattr(settings, "accepted_lead_retention_days", 0)
    now = datetime.now(UTC)
    old = now - timedelta(days=400)
    with Session() as db:
        db.add_all([
            RateLimitHit(scope="s", key_hash="k", created_at=now - timedelta(days=30)),
            RateLimitHit(scope="s", key_hash="k", created_at=now),
            NotificationOutbox(kind="owner", recipient="a@b.c", subject="old sent",
                               status="sent", sent_at=now - timedelta(days=60),
                               updated_at=now - timedelta(days=60)),
            NotificationOutbox(kind="owner", recipient="a@b.c", subject="old failed",
                               status="failed", updated_at=now - timedelta(days=60)),
            NotificationOutbox(kind="owner", recipient="a@b.c", subject="pending old",
                               status="pending", updated_at=now - timedelta(days=60)),
            AgentLlmUsage(day=(now - timedelta(days=200)).date().isoformat(), calls=3),
            AgentLlmUsage(day=now.date().isoformat(), calls=1),
        ])
        # 60 revisions for one entity: cap keeps newest 50.
        for i in range(60):
            db.add(ContentRevision(entity_type="project", entity_id=1,
                                   action="before_update", snapshot={"i": i},
                                   created_at=now - timedelta(days=1, minutes=60 - i)))
        # Old revisions for another entity: age purge keeps the newest.
        for i in range(3):
            db.add(ContentRevision(entity_type="article", entity_id=2,
                                   action="before_update", snapshot={"i": i},
                                   created_at=old + timedelta(days=i)))
        # Session created long ago but active yesterday: must survive.
        active = AgentSession(token_hash="active", created_at=old,
                              updated_at=now - timedelta(days=1))
        stale = AgentSession(token_hash="stale", created_at=old, updated_at=old)
        db.add_all([active, stale])
        db.flush()
        db.add(AgentMessage(session_id=active.id, role="visitor", content="hi",
                            created_at=now - timedelta(days=1)))
        accepted = AgentLead(session_id=stale.id, name="Accepted", status="accepted",
                             created_at=old, updated_at=old)
        db.add(accepted)
        db.commit()
        active_id, stale_id = active.id, stale.id

    with Session() as db:
        counts = run_retention(db, now=now)
    assert counts["rate_limit_hits"] == 1
    assert counts["notification_outbox"] == 2
    assert counts["agent_llm_usage"] == 1
    assert counts["accepted_leads"] == 0  # kept by default: owner decision
    with Session() as db:
        assert db.query(RateLimitHit).count() == 1
        assert [r.subject for r in db.query(NotificationOutbox)] == ["pending old"]
        assert db.query(ContentRevision).filter(
            ContentRevision.entity_type == "project").count() == 50
        article_revs = db.query(ContentRevision).filter(
            ContentRevision.entity_type == "article").all()
        assert len(article_revs) == 1 and article_revs[0].snapshot == {"i": 2}
        assert db.get(AgentSession, active_id) is not None
        assert db.get(AgentSession, stale_id) is None
        lead = db.query(AgentLead).one()
        assert lead.name == "Accepted" and lead.session_id is None


def test_retention_claim_rolls_back_when_purge_fails(client_db, monkeypatch):
    _client, Session = client_db
    from app.services import retention

    now = datetime.now(UTC)
    with Session() as db:
        db.add(RetentionState(id=1, last_run_at=now - timedelta(days=2)))
        db.commit()

    def boom(db, now=None):
        raise RuntimeError("purge exploded")

    monkeypatch.setattr(retention, "run_retention", boom)
    with Session() as db, pytest.raises(RuntimeError):
        retention.run_retention_if_due(db, now=now)
    with Session() as db:
        state = db.get(RetentionState, 1)
        # Claim did not advance: next poll retries the same day.
        assert state.last_run_at.replace(tzinfo=UTC) == now - timedelta(days=2)


# --- 3. Malformed LLM output ----------------------------------------------

def _prepared():
    return {"messages": [{"role": "user", "content": "hi"}], "snapshot": [],
            "fallback": "Deterministic fallback", "llm_available": True}


def test_llm_malformed_shapes_fall_back_never_500(monkeypatch):
    from app.services import agent_brain

    monkeypatch.setattr(settings, "agent_llm_enabled", True)
    monkeypatch.setattr(settings, "agent_llm_api_key", "test-key")
    monkeypatch.setattr(settings, "agent_llm_model", "test-model")

    malformed = [
        {"tool_calls": "not-a-list", "content": "x"},
        {"tool_calls": ["junk", 42, None], "content": ""},
        {"tool_calls": [{"function": "junk"}], "content": ""},
        {"content": [{"type": "text", "text": "Hello "}, {"type": "text", "text": "world"}]},
        {"content": [{"type": "image", "url": "x"}]},
        {"content": 12345},
        "plain string reply",
        42,
        None,
    ]
    for message in malformed:
        monkeypatch.setattr(agent_brain, "_provider_chat",
                            lambda *a, _m=message, **k: _m)
        result = agent_brain.complete_prepared(_prepared(), "en")
        assert isinstance(result, str) and result, message
    # Content-parts list is joined, not crashed on.
    monkeypatch.setattr(agent_brain, "_provider_chat",
                        lambda *a, **k: {"content": [{"type": "text", "text": "Joined reply"}]})
    assert agent_brain.complete_prepared(_prepared(), "en") == "Joined reply"


def test_llm_base_url_requires_https_except_localhost():
    from pydantic import ValidationError

    from app.core.config import Settings

    with pytest.raises(ValidationError):
        Settings(agent_llm_base_url="http://provider.example.com/v1")
    assert Settings(agent_llm_base_url="http://127.0.0.1:11434/v1")
    assert Settings(agent_llm_base_url="http://localhost:11434/v1")
    assert Settings(agent_llm_base_url="https://api.openai.com/v1")


def test_llm_redirect_not_followed_and_response_capped(monkeypatch):
    import urllib.error
    import urllib.request

    from app.services import agent_brain

    monkeypatch.setattr(settings, "agent_llm_enabled", True)
    monkeypatch.setattr(settings, "agent_llm_api_key", "secret-key")
    monkeypatch.setattr(settings, "agent_llm_model", "test-model")
    monkeypatch.setattr(settings, "agent_llm_base_url", "https://provider.invalid/v1")

    handler = agent_brain._NoRedirectHandler()
    request = urllib.request.Request("https://provider.invalid/v1/chat/completions")
    assert handler.redirect_request(request, None, 302, "Found", {}, "https://evil.example/") is None

    class HugeResponse:
        def read(self, size=-1):
            return b"x" * (agent_brain.MAX_PROVIDER_RESPONSE_BYTES + 1)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    class FakeOpener:
        def open(self, req, timeout=None):
            assert req.headers.get("Authorization") == "Bearer secret-key"
            return HugeResponse()

    monkeypatch.setattr(agent_brain.urllib.request, "build_opener",
                        lambda *a, **k: FakeOpener())
    assert agent_brain._provider_chat([{"role": "user", "content": "hi"}]) is None
    assert urllib.error.URLError  # imported for clarity


# --- 4. Races ---------------------------------------------------------------

def test_slug_conflict_is_clean_and_restore_revision_conflicts(client_db):
    client, Session = client_db
    headers = _auth(client)
    first = client.post("/api/v1/admin/projects", json={"title": "Same Title"},
                        headers=headers)
    second = client.post("/api/v1/admin/projects", json={"title": "Same Title"},
                         headers=headers)
    assert first.status_code == 201 and second.status_code == 201
    assert first.json()["slug"] != second.json()["slug"]

    # Revision whose slug is now owned by another row -> 409, not 500.
    with Session() as db:
        revision = ContentRevision(
            entity_type="project", entity_id=999, action="before_delete",
            snapshot={"id": 999, "slug": first.json()["slug"], "title": "Ghost",
                      "status": "draft", "cover_media_id": 424242,
                      "created_at": "2026-01-01T00:00:00+00:00",
                      "updated_at": "2026-01-01T00:00:00+00:00"})
        db.add(revision)
        db.commit()
        revision_id = revision.id
    response = client.post(f"/api/v1/admin/revisions/{revision_id}/restore",
                           headers=headers)
    assert response.status_code == 409, response.text

    # Missing media reference is cleared instead of an FK 500; the
    # ISO timestamp string is parsed (Postgres TIMESTAMP detection).
    with Session() as db:
        revision = ContentRevision(
            entity_type="project", entity_id=998, action="before_delete",
            snapshot={"id": 998, "slug": "ghost-project", "title": "Ghost",
                      "status": "draft", "cover_media_id": 424242,
                      "media_ids": [424242],
                      "created_at": "2026-01-01T00:00:00+00:00",
                      "updated_at": "2026-01-01T00:00:00+00:00"})
        db.add(revision)
        db.commit()
        revision_id = revision.id
    response = client.post(f"/api/v1/admin/revisions/{revision_id}/restore",
                           headers=headers)
    assert response.status_code == 200, response.text
    assert response.json()["cover_media_id"] is None
    assert response.json()["media_ids"] == []


def test_duplicate_confirm_creates_one_lead_and_summary_has_opening(client_db):
    client, Session = client_db
    token = client.post("/api/v1/public/agent/session",
                        json={"language": "en"}).json()["session_token"]

    def msg(content, cid):
        response = client.post("/api/v1/public/agent/message", json={
            "session_token": token, "content": content, "client_message_id": cid})
        assert response.status_code == 200, response.text
        return response.json()

    msg("I want to request a project for my clinic booking system", "m1")
    msg("Sara", "m2")
    msg("sara@example.com", "m3")
    msg("new project", "m4")
    msg("Booking system with reminders", "m5")
    summary = msg("next month", "m6")["reply"]
    assert "clinic booking system" in summary  # initial_message included
    assert msg("yes", "m7")["lead_created"] is True
    again = msg("yes", "m8")  # parallel/retried confirm, new client id
    assert again["lead_created"] is True
    with Session() as db:
        leads = db.query(AgentLead).all()
        assert len(leads) == 1
        assert "clinic booking system" in leads[0].summary


def test_whitespace_only_agent_message_rejected(client_db):
    client, _Session = client_db
    token = client.post("/api/v1/public/agent/session",
                        json={"language": "en"}).json()["session_token"]
    response = client.post("/api/v1/public/agent/message", json={
        "session_token": token, "content": "   \n\t "})
    assert response.status_code == 422


# --- 5. Notification loss + poll gating ------------------------------------

def test_notified_at_only_when_notification_queued(client_db, monkeypatch):
    client, Session = client_db
    import app.api.agent as agent_api

    # SMTP unconfigured / throttled: enqueue returns None.
    monkeypatch.setattr(agent_api, "_enqueue_new_visitor", lambda db, s, b: None)
    monkeypatch.setattr(agent_api, "enqueue_owner", lambda db, s, b: None)
    token = client.post("/api/v1/public/agent/session",
                        json={"language": "en"}).json()["session_token"]
    client.post("/api/v1/public/agent/message", json={
        "session_token": token, "content": "Hello there"})
    with Session() as db:
        session = db.query(AgentSession).one()
        assert session.notified_at is None  # not lost: retry stays possible

    sent = []
    monkeypatch.setattr(agent_api, "_enqueue_new_visitor",
                        lambda db, s, b: sent.append(s) or True)
    client.post("/api/v1/public/agent/message", json={
        "session_token": token, "content": "I want to request a project"})
    with Session() as db:
        session = db.query(AgentSession).one()
        assert session.notified_at is not None
    assert sent and "serious visitor" in sent[0]


def test_poll_messages_respects_agent_enabled(client_db, monkeypatch):
    client, _Session = client_db
    token = client.post("/api/v1/public/agent/session",
                        json={"language": "en"}).json()["session_token"]
    ok = client.get("/api/v1/public/agent/messages",
                    headers={"X-Agent-Session": token})
    assert ok.status_code == 200
    assert ok.headers.get("cache-control") == "no-store"
    monkeypatch.setattr(settings, "agent_enabled", False)
    disabled = client.get("/api/v1/public/agent/messages",
                          headers={"X-Agent-Session": token})
    assert disabled.status_code == 503


# --- 6. Cache headers --------------------------------------------------------

def test_public_error_responses_not_publicly_cached(client_db):
    client, _Session = client_db
    missing = client.get("/api/v1/public/projects/no-such-slug")
    assert missing.status_code == 404
    assert "public" not in missing.headers.get("cache-control", "")
    ok = client.get("/api/v1/public/projects")
    assert ok.status_code == 200
    assert "public" in ok.headers.get("cache-control", "")


# --- 7. Profile singleton ----------------------------------------------------

def test_profile_singleton_constraint_and_ordered_reads(client_db):
    client, Session = client_db
    headers = _auth(client)
    first = client.get("/api/v1/admin/profile", headers=headers)
    assert first.status_code == 200, first.text
    with Session() as db:
        db.add(Profile(display_name="Duplicate"))
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
        # Legacy duplicate with NULL key (pre-migration data; the ORM
        # omits None columns with server defaults, so insert via Core):
        # reads stay deterministic (oldest row wins).
        from sqlalchemy import insert as core_insert

        existing = db.query(Profile).one()
        values = {c.name: getattr(existing, c.name)
                  for c in Profile.__table__.columns if c.name != "id"}
        values.update(display_name="Legacy duplicate", singleton_key=None)
        db.execute(core_insert(Profile.__table__).values(**values))
        db.commit()
    public = client.get("/api/v1/public/profile")
    assert public.status_code == 200
    assert public.json()["id"] == first.json()["id"]
    assert "singleton_key" not in public.json()


# --- 8. Partial settings PUT --------------------------------------------------

def test_partial_settings_put_merges_section(client_db):
    client, _Session = client_db
    headers = _auth(client)
    full = client.put("/api/v1/admin/settings", headers=headers, json={
        "general": {"website_title": "Title", "website_description": "Desc",
                    "default_language": "ar", "allow_arabic": True,
                    "footer_text": "Footer"}})
    assert full.status_code == 200, full.text
    partial = client.put("/api/v1/admin/settings", headers=headers, json={
        "general": {"website_title": "New Title"}})
    assert partial.status_code == 200, partial.text
    general = partial.json()["general"]
    assert general["website_title"] == "New Title"
    assert general["website_description"] == "Desc"
    assert general["footer_text"] == "Footer"
    assert general["default_language"] == "ar"


# --- 9. Misc ------------------------------------------------------------------

def test_forbidden_topics_arabic_normalization(monkeypatch):
    from app.services.agent_text import is_forbidden

    monkeypatch.setattr(settings, "agent_forbidden_topics", "المشروع السري,Project-X")
    assert is_forbidden("احكي عن المشروع السرّي")      # diacritic
    assert is_forbidden("احكي عن المشروع-السري")       # separator
    assert is_forbidden("ما هو ألمشروع السرى")          # hamza/ى variants
    assert is_forbidden("Tell me about project x")
    assert not is_forbidden("Tell me about published projects")


def test_persona_corrupt_json_degrades_and_caches(tmp_path):
    from app.services.agent_persona import load_persona

    bad = tmp_path / "persona.json"
    bad.write_text("{not json", encoding="utf-8")
    assert load_persona(str(bad)) == {}
    assert load_persona(str(bad)) == {}  # cached, no raise
    bad.write_text(json.dumps({"owner": {"title_en": "Engineer"}}), encoding="utf-8")
    assert load_persona(str(bad))["owner"]["title_en"] == "Engineer"
    bad.write_text(json.dumps(["not", "a", "dict"]), encoding="utf-8")
    assert load_persona(str(bad)) == {}


def test_create_admin_validation_parity():
    from app.scripts.create_admin import validate_admin_credentials

    assert validate_admin_credentials(" Admin@Example.com ", "x" * 12) == "admin@example.com"
    for email, password in [("not-an-email", "x" * 12),
                            ("a@b.c" + "x" * 300, "x" * 12),
                            ("admin@example.com", "short"),
                            ("admin@example.com", "x" * 257)]:
        with pytest.raises(SystemExit):
            validate_admin_credentials(email, password)


def test_feed_pubdate_has_timezone(client_db):
    client, Session = client_db
    from app.models import Article

    with Session() as db:
        db.add(Article(slug="hello", title="Hello", status="published",
                       created_at=datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC).replace(tzinfo=None)))  # naive (SQLite)
        db.commit()
    feed = client.get("/feed.xml")
    assert feed.status_code == 200
    assert "<pubDate>Fri, 02 Jan 2026 03:04:05 GMT</pubDate>" in feed.text


# --- 10-15. Infra / docs (static) --------------------------------------------

def _read(relative):
    return (ROOT / relative).read_text(encoding="utf-8")


def test_dockerignore_excludes_secrets_tests_and_dbs():
    backend = _read("backend/.dockerignore")
    for pattern in (".env.*", "!.env.example", "tests", "*.db", ".pytest_cache"):
        assert pattern in backend
    frontend = _read("frontend/.dockerignore")
    for pattern in (".env.*", "!.env.example", "node_modules", "dist"):
        assert pattern in frontend


def test_compose_logging_healthcheck_and_db_limits():
    compose = _read("docker-compose.yml")
    assert compose.count("logging: *default-logging") == 3
    assert 'max-size: "10m"' in compose
    frontend = compose.split("  frontend:")[1]
    assert "healthcheck:" in frontend and "wget" in frontend
    db = compose.split("  db:")[1].split("  backend:")[0]
    assert "mem_limit:" in db and "cap_drop:" in db


def test_nginx_proto_csp_and_caching():
    nginx = _read("frontend/deploy-nginx.conf")
    assert "proxy_set_header X-Forwarded-Proto $scheme;" in nginx
    assert "proxy_set_header X-Forwarded-Proto $http_x_forwarded_proto;" not in nginx
    assert "gzip_proxied any;" in nginx
    assert "immutable" in nginx and '"no-cache"' in nginx
    assert "location ^~ /uploads/" in nginx  # regex 404 must not shadow uploads
    headers = _read("frontend/nginx-security-headers.conf")
    assert "object-src 'none'" in headers and "media-src 'self' blob:" in headers
    # img-src https: is a documented tradeoff for owner-embedded images.
    assert "img-src 'self' data: blob: https:" in headers
    assert "img-src" in _read("docs/OPERATIONS.md")


def test_readmes_match_current_stack():
    for name in ("README.md", "README_AR.md"):
        text = _read(name)
        assert "Vite 5" not in text, name
        assert "Vite 7" in text, name
        assert "Node.js 22" in text or "Node 22" in text, name
        assert "npm ci" in text, name
        assert "agent_knowledge" in text, name
        assert "feed.xml" in text, name
    assert "14 shells" in _read("README.md")
    assert "six jobs" in _read("README.md")
