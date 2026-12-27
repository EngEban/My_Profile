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
from app.models import AdminUser


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient, None, None]:
    test_engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    TestingSessionLocal = sessionmaker(bind=test_engine, autoflush=False, autocommit=False)
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    Base.metadata.create_all(bind=test_engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestingSessionLocal() as db:
        db.add(AdminUser(email="admin@example.com",
                         password_hash=hash_password("a-very-strong-test-password")))
        db.commit()
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()
        test_engine.dispose()


def _login(client):
    r = client.post("/api/v1/auth/login",
                    json={"email": "admin@example.com", "password": "a-very-strong-test-password"})
    assert r.status_code == 200, r.text
    client.headers["X-CSRF-Protection"] = "1"


def _session(client, lang="en"):
    r = client.post("/api/v1/public/agent/session", json={"language": lang})
    assert r.status_code == 200, r.text
    return r.json()


def _msg(client, token, content):
    r = client.post("/api/v1/public/agent/message",
                    json={"session_token": token, "content": content})
    assert r.status_code == 200, r.text
    return r.json()


def test_owner_takeover_end_to_end(client, monkeypatch):
    sent = []
    import app.api.agent as agent_api
    monkeypatch.setattr(agent_api, "enqueue_owner", lambda db, s, b: sent.append(s) or True)
    data = _session(client)
    token = data["session_token"]
    assert data["greeting_message_id"] > 0
    first = _msg(client, token, "Hello, I need help with a project")
    assert first["visitor_message_id"] > data["greeting_message_id"]
    assert first["reply_message_id"] > first["visitor_message_id"]

    _login(client)
    sessions = client.get("/api/v1/admin/agent/sessions").json()["items"]
    mine = [s for s in sessions if s["unread_count"] >= 1 and s["last_message"]]
    assert mine, sessions
    sid = mine[0]["id"]
    assert mine[0]["unread_count"] >= 1

    transcript = client.get(f"/api/v1/admin/agent/sessions/{sid}/messages")
    assert transcript.status_code == 200, transcript.text
    contents = [m["content"] for m in transcript.json()["items"]]
    assert any("need help" in c for c in contents)
    # Reading the transcript clears the unread marker.
    after = client.get("/api/v1/admin/agent/sessions").json()["items"]
    assert next(s for s in after if s["id"] == sid)["unread_count"] == 0

    reply = client.post(f"/api/v1/admin/agent/sessions/{sid}/reply",
                        json={"content": "Hi, this is Eban. Tell me more."})
    assert reply.status_code == 200, reply.text
    assert reply.json()["message_id"] > 0

    poll = client.get("/api/v1/public/agent/messages",
                      params={"after_id": first["reply_message_id"]},
                      headers={"X-Agent-Session": token})
    assert poll.status_code == 200, poll.text
    items = poll.json()["items"]
    assert [m["content"] for m in items] == ["Hi, this is Eban. Tell me more."]
    assert poll.json()["mode"] == "owner"

    # Owner mode: acknowledge once only, then stay silent; notify at most once.
    sent.clear()
    ack = _msg(client, token, "Sure, it is a RAG system")
    assert ack["reply"] and "Eban" in ack["reply"]
    silent = _msg(client, token, "Are you there?")
    assert silent["reply"] is None
    assert silent["reply_message_id"] is None
    assert len(sent) <= 1

    release = client.post(f"/api/v1/admin/agent/sessions/{sid}/release")
    assert release.status_code == 200, release.text
    assert release.json()["mode"] == "agent"
    back = _msg(client, token, "What are your services?")
    assert back["mode"] == "agent" and back["reply"]


def test_token_cannot_read_another_session(client):
    a = _session(client)["session_token"]
    b = _session(client)["session_token"]
    _msg(client, a, "secret from A")
    poll_b = client.get("/api/v1/public/agent/messages",
                        headers={"X-Agent-Session": b}).json()["items"]
    assert not any("secret from A" in m["content"] for m in poll_b)
    bad = client.get("/api/v1/public/agent/messages",
                     headers={"X-Agent-Session": "x" * 32})
    assert bad.status_code == 404
    # Token must not be accepted in the query string anymore.
    qs = client.get("/api/v1/public/agent/messages", params={"session_token": a})
    assert qs.status_code in (400, 401, 404, 422)


def test_close_session_and_pagination(client):
    data = _session(client)
    token = data["session_token"]
    _msg(client, token, "one")
    _msg(client, token, "two")
    _login(client)
    sid = client.get("/api/v1/admin/agent/sessions").json()["items"][0]["id"]
    page = client.get(f"/api/v1/admin/agent/sessions/{sid}/messages",
                      params={"limit": 2}).json()
    assert len(page["items"]) == 2 and page["has_more"] is True
    page2 = client.get(f"/api/v1/admin/agent/sessions/{sid}/messages",
                       params={"limit": 2, "after_id": page["next_after_id"]}).json()
    assert page2["items"] and page2["items"][0]["id"] > page["items"][-1]["id"]

    close = client.post(f"/api/v1/admin/agent/sessions/{sid}/close")
    assert close.status_code == 200 and close.json()["mode"] == "closed"
    poll = client.get("/api/v1/public/agent/messages",
                      headers={"X-Agent-Session": token})
    assert poll.status_code == 200 and poll.json()["mode"] == "closed"
    gone = client.post("/api/v1/public/agent/message",
                       json={"session_token": token, "content": "hello?"})
    assert gone.status_code == 404
    assert client.post(f"/api/v1/admin/agent/sessions/{sid}/reply",
                       json={"content": "late"}).status_code == 409
