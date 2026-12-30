"""Phase 3: runtime reads control state from DB; SMTP from DB."""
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
from app.models import AdminUser, NotificationOutbox
from app.services import agent_control, notifications
from app.services.agent_text import is_forbidden


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient, None, None]:
    test_engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    TestingSessionLocal = sessionmaker(bind=test_engine, autoflush=False, autocommit=False)
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    monkeypatch.setattr(settings, "agent_secrets_key", "test-secrets-key-" + "x" * 40)
    monkeypatch.setattr(settings, "smtp_host", None)
    monkeypatch.setattr(settings, "notify_email_to", None)
    Base.metadata.create_all(bind=test_engine)
    agent_control.invalidate_snapshot()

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
        agent_control.invalidate_snapshot()
        test_engine.dispose()


def _login(client):
    r = client.post("/api/v1/auth/login",
                    json={"email": "admin@example.com",
                          "password": "a-very-strong-test-password"})
    assert r.status_code == 200, r.text
    client.headers["X-CSRF-Protection"] = "1"


def _settings(client):
    return client.get("/api/v1/admin/agent/control/settings").json()


def test_disabled_in_dashboard_blocks_agent(client):
    _login(client)
    current = _settings(client)
    current["enabled"] = False
    assert client.put("/api/v1/admin/agent/control/settings",
                      json=current).status_code == 200
    r = client.post("/api/v1/public/agent/session", json={"language": "en"})
    assert r.status_code == 503
    current["enabled"] = True
    client.put("/api/v1/admin/agent/control/settings", json=current)
    r = client.post("/api/v1/public/agent/session", json={"language": "en"})
    assert r.status_code == 200, r.text


def test_forbidden_topics_from_dashboard(client):
    _login(client)
    current = _settings(client)
    current["forbidden_topics"] = "المشروع السري"
    client.put("/api/v1/admin/agent/control/settings", json=current)
    assert is_forbidden("احكيلي عن المشروع السرّي")
    current["forbidden_topics"] = ""
    client.put("/api/v1/admin/agent/control/settings", json=current)
    assert not is_forbidden("احكيلي عن المشروع السري")


def test_knowledge_from_dashboard_used_in_retrieval(client):
    _login(client)
    current = _settings(client)
    current["knowledge"] = {"approved_facts": [{
        "id": "dashboard-fact", "en": "Eban builds dashboard-controlled agents.",
        "ar": "إيبان يبني وكلاء يتحكم بهم من لوحة التحكم.",
        "keywords": ["dashboard", "لوحة"]}]}
    client.put("/api/v1/admin/agent/control/settings", json=current)
    from app.services.agent_persona import load_persona
    assert load_persona()["approved_facts"][0]["id"] == "dashboard-fact"


def test_smtp_from_dashboard_enqueues_and_sends(client, monkeypatch):
    _login(client)
    r = client.put("/api/v1/admin/agent/control/notifications", json={
        "enabled": True, "smtp_host": "smtp.gmail.com", "smtp_port": 587,
        "smtp_username": "owner@gmail.com", "smtp_password": "app-pw",
        "smtp_from": "owner@gmail.com", "notify_email_to": "owner@gmail.com",
        "smtp_use_tls": True})
    assert r.status_code == 200, r.text
    db = next(app.dependency_overrides[get_db]())
    try:
        row = notifications.enqueue_owner(db, "Subject", "Body")
        assert row is not None and row.recipient == "owner@gmail.com"
        db.commit()
        sent = []
        monkeypatch.setattr(notifications, "_send_email",
                            lambda *a, **k: sent.append((a, k)))
        result = notifications.process_outbox_once(db)
        assert result["sent"] == 1 and len(sent) == 1
        assert db.query(NotificationOutbox).first().status == "sent"
    finally:
        db.close()


def test_test_email_endpoint(client, monkeypatch):
    _login(client)
    r = client.post("/api/v1/admin/agent/control/notifications/test")
    assert r.status_code == 200 and r.json()["ok"] is False
    client.put("/api/v1/admin/agent/control/notifications", json={
        "enabled": True, "smtp_host": "smtp.gmail.com", "smtp_port": 587,
        "smtp_username": "owner@gmail.com", "smtp_password": "app-pw",
        "smtp_from": "owner@gmail.com", "notify_email_to": "owner@gmail.com",
        "smtp_use_tls": True})
    monkeypatch.setattr(notifications, "_send_email", lambda *a, **k: None)
    r = client.post("/api/v1/admin/agent/control/notifications/test")
    assert r.status_code == 200 and r.json()["ok"] is True
    assert "app-pw" not in r.text
