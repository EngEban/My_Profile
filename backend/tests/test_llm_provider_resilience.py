import http.client
import json
import threading
import time
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.deps import get_db
from app.core.config import settings
from app.db.base import Base
from app.main import app
from app.models import AgentLlmUsage, AgentMessage, AgentSession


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
    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            yield client, Session
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def _enable_llm(monkeypatch, base_url="https://provider.invalid/v1"):
    monkeypatch.setattr(settings, "agent_llm_enabled", True)
    monkeypatch.setattr(settings, "agent_llm_api_key", "test-key")
    monkeypatch.setattr(settings, "agent_llm_model", "test-model")
    monkeypatch.setattr(settings, "agent_llm_base_url", base_url)


def _session(client):
    response = client.post("/api/v1/public/agent/session", json={"language": "en"})
    assert response.status_code == 200, response.text
    return response.json()["session_token"]


def _message(client, token, content="Tell me about your services", client_message_id="msg-1"):
    return client.post("/api/v1/public/agent/message", json={
        "session_token": token, "content": content,
        "client_message_id": client_message_id})


class _Server:
    def __init__(self, handler):
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return f"http://127.0.0.1:{self.httpd.server_address[1]}/v1"

    def __exit__(self, *args):
        self.httpd.shutdown()
        self.httpd.server_close()


def test_dropped_provider_connection_falls_back(client_db, monkeypatch):
    client, _Session = client_db

    class Drop(BaseHTTPRequestHandler):
        def do_POST(self):
            self.connection.close()

        def log_message(self, *args):
            pass

    with _Server(Drop) as base_url:
        _enable_llm(monkeypatch, base_url)
        token = _session(client)
        response = _message(client, token)
        retry = _message(client, token)
    assert response.status_code == 200, response.text
    assert retry.status_code == 200, retry.text
    assert retry.json()["duplicate"] is True
    assert response.json()["reply"]


def test_provider_http_exception_falls_back(monkeypatch):
    from app.services import agent_brain

    _enable_llm(monkeypatch)

    def boom(*args, **kwargs):
        raise http.client.BadStatusLine("garbage")

    # Provider calls go through a no-redirect opener (Authorization
    # must never be resent to a redirect target), not urlopen.
    monkeypatch.setattr(agent_brain.urllib.request, "build_opener", boom)
    prepared = {"messages": [{"role": "user", "content": "hi"}], "snapshot": [],
                "fallback": "Deterministic fallback", "llm_available": True}
    assert agent_brain.complete_prepared(prepared, "en") == "Deterministic fallback"


def test_slow_provider_respects_one_total_deadline(monkeypatch):
    from app.services import agent_brain

    calls = []

    class Slow(BaseHTTPRequestHandler):
        def do_POST(self):
            calls.append(1)
            time.sleep(0.6)
            body = json.dumps({"choices": [{"message": (
                {"tool_calls": [{"id": "c1", "type": "function", "function": {
                    "name": "list_projects", "arguments": "{}"}}]}
                if len(calls) == 1 else {"content": "Provider answer"})}]})
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body.encode())

        def log_message(self, *args):
            pass

    with _Server(Slow) as base_url:
        _enable_llm(monkeypatch, base_url)
        monkeypatch.setattr(settings, "agent_llm_timeout_seconds", 1)
        prepared = {"messages": [{"role": "user", "content": "hi"}], "snapshot": [],
                    "fallback": "Deterministic fallback", "llm_available": True}
        started = time.monotonic()
        reply = agent_brain.complete_prepared(prepared, "en")
        elapsed = time.monotonic() - started
    assert reply == "Deterministic fallback"
    assert elapsed < 1.45


def test_daily_cap_counts_every_tool_round(client_db, monkeypatch):
    client, Session = client_db
    from app.services import agent_brain

    _enable_llm(monkeypatch)
    monkeypatch.setattr(settings, "agent_llm_daily_call_cap", 2)
    calls = []

    def fake_provider(messages, tools=None, **kwargs):
        calls.append(1)
        return {"tool_calls": [{"id": f"c{len(calls)}", "type": "function", "function": {
            "name": "list_projects", "arguments": "{}"}}]}

    monkeypatch.setattr(agent_brain, "_provider_chat", fake_provider)
    token = _session(client)
    response = _message(client, token)
    assert response.status_code == 200, response.text
    assert len(calls) == 2
    with Session() as db:
        assert db.query(AgentLlmUsage).one().calls == 2


def test_exception_after_commit_does_not_leave_processing(client_db, monkeypatch):
    client, Session = client_db
    from app.services import agent_brain

    def boom(*args, **kwargs):
        raise RuntimeError("forced after commit")

    monkeypatch.setattr(agent_brain, "complete_prepared", boom)
    token = _session(client)
    response = _message(client, token)
    retry = _message(client, token)
    assert response.status_code == 200, response.text
    assert retry.status_code == 200, retry.text
    assert retry.json()["duplicate"] is True
    with Session() as db:
        visitor = db.query(AgentMessage).filter(AgentMessage.role == "visitor").one()
        assert visitor.response_payload.get("status") != "processing"


def test_stale_processing_is_reprocessed_without_duplicate_visitor(client_db):
    client, Session = client_db
    token = _session(client)
    with Session() as db:
        session = db.query(AgentSession).one()
        db.add(AgentMessage(
            session_id=session.id, role="visitor", content="Tell me about your services",
            client_message_id="stale-1", response_payload={"status": "processing"},
            created_at=datetime.now(UTC) - timedelta(seconds=61)))
        db.commit()
    response = _message(client, token, client_message_id="stale-1")
    retry = _message(client, token, client_message_id="stale-1")
    assert response.status_code == 200, response.text
    assert retry.status_code == 200, retry.text
    assert retry.json()["duplicate"] is True
    with Session() as db:
        assert db.query(AgentMessage).filter(AgentMessage.role == "visitor").count() == 1


def test_takeover_during_provider_call_drops_agent_reply(client_db, monkeypatch):
    client, Session = client_db
    from app.services import agent_brain

    _enable_llm(monkeypatch)

    def fake_provider(messages, tools=None, **kwargs):
        with Session() as db:
            session = db.query(AgentSession).one()
            session.mode = "owner"
            db.commit()
        return {"content": "Provider answer that must be dropped."}

    monkeypatch.setattr(agent_brain, "_provider_chat", fake_provider)
    token = _session(client)
    response = _message(client, token)
    assert response.status_code == 200, response.text
    assert response.json()["mode"] == "owner"
    assert response.json()["reply"] is None
    with Session() as db:
        replies = db.query(AgentMessage).filter(AgentMessage.role == "agent").all()
        assert len(replies) == 1  # greeting only
