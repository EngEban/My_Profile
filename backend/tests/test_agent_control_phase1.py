"""Phase 1: agent control data model, encryption, admin CRUD."""
from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.deps import get_db
from app.core import secrets as secret_box
from app.core.config import settings
from app.core.security import hash_password
from app.db.base import Base
from app.main import app
from app.models import AdminUser, AgentProvider


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient, None, None]:
    test_engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    TestingSessionLocal = sessionmaker(bind=test_engine, autoflush=False, autocommit=False)
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    monkeypatch.setattr(settings, "agent_secrets_key", "test-secrets-key-" + "x" * 40)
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
                    json={"email": "admin@example.com",
                          "password": "a-very-strong-test-password"})
    assert r.status_code == 200, r.text
    client.headers["X-CSRF-Protection"] = "1"


def test_encryption_roundtrip_and_wrong_key(monkeypatch):
    monkeypatch.setattr(settings, "agent_secrets_key", "k" * 40)
    cipher = secret_box.encrypt_secret("gsk_secret_value")
    assert "gsk_secret_value" not in cipher
    assert secret_box.decrypt_secret(cipher) == "gsk_secret_value"
    monkeypatch.setattr(settings, "agent_secrets_key", "z" * 40)
    with pytest.raises(secret_box.SecretDecryptError):
        secret_box.decrypt_secret(cipher)


def test_encryption_requires_env_secret(monkeypatch):
    monkeypatch.setattr(settings, "agent_secrets_key", None)
    with pytest.raises(secret_box.SecretsNotConfigured):
        secret_box.encrypt_secret("anything")


def test_control_endpoints_require_admin(client):
    assert client.get("/api/v1/admin/agent/control/settings").status_code in (401, 403)
    assert client.get("/api/v1/admin/agent/control/providers").status_code in (401, 403)
    assert client.get("/api/v1/admin/agent/control/notifications").status_code in (401, 403)


def test_settings_seeded_from_persona_and_env(client):
    _login(client)
    r = client.get("/api/v1/admin/agent/control/settings")
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["enabled"] is True
    assert data["knowledge"].get("approved_facts"), "seeded from persona.json"
    assert data["secrets_configured"] is True


def test_settings_update_persists(client):
    _login(client)
    current = client.get("/api/v1/admin/agent/control/settings").json()
    current["forbidden_topics"] = "موضوع سري, secret topic"
    current["max_messages_per_session"] = 25
    r = client.put("/api/v1/admin/agent/control/settings", json=current)
    assert r.status_code == 200, r.text
    again = client.get("/api/v1/admin/agent/control/settings").json()
    assert again["max_messages_per_session"] == 25
    assert "secret topic" in again["forbidden_topics"]


def test_provider_crud_masked_key(client):
    _login(client)
    r = client.post("/api/v1/admin/agent/control/providers", json={
        "name": "Groq main", "preset": "groq",
        "base_url": "https://api.groq.com/openai/v1",
        "model": "llama-3.3-70b-versatile", "api_key": "gsk_test_key_123",
        "priority": 10, "enabled": True, "daily_cap": 500})
    assert r.status_code == 200, r.text
    created = r.json()
    assert created["has_api_key"] is True
    assert "gsk_test_key_123" not in r.text
    listed = client.get("/api/v1/admin/agent/control/providers").json()
    assert "gsk_test_key_123" not in str(listed)
    assert {p["key"] for p in listed["presets"]} >= {"groq", "gemini", "custom"}
    # Update without api_key keeps the stored key.
    r = client.patch(f"/api/v1/admin/agent/control/providers/{created['id']}", json={
        "name": "Groq main", "preset": "groq",
        "base_url": "https://api.groq.com/openai/v1",
        "model": "llama-3.1-8b-instant", "priority": 5,
        "enabled": True, "daily_cap": 300})
    assert r.status_code == 200 and r.json()["has_api_key"] is True
    r = client.delete(f"/api/v1/admin/agent/control/providers/{created['id']}")
    assert r.status_code == 200


def test_provider_key_stored_encrypted(client):
    _login(client)
    client.post("/api/v1/admin/agent/control/providers", json={
        "name": "Gemini", "preset": "gemini",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "model": "gemini-2.5-flash", "api_key": "AIza_test_key",
        "priority": 20, "enabled": True, "daily_cap": 200})
    db = next(app.dependency_overrides[get_db]())
    try:
        row = db.query(AgentProvider).first()
        assert row is not None and row.api_key_encrypted
        assert "AIza_test_key" not in row.api_key_encrypted
        assert secret_box.decrypt_secret(row.api_key_encrypted) == "AIza_test_key"
    finally:
        db.close()


def test_provider_rejects_http_remote_and_metadata(client):
    _login(client)
    for url in ("http://api.example.com/v1", "https://169.254.169.254/latest"):
        r = client.post("/api/v1/admin/agent/control/providers", json={
            "name": "Bad", "preset": "custom", "base_url": url,
            "model": "m", "priority": 1, "enabled": True, "daily_cap": 10})
        assert r.status_code == 422, (url, r.text)


def test_notifications_masked_password(client):
    _login(client)
    r = client.put("/api/v1/admin/agent/control/notifications", json={
        "enabled": True, "smtp_host": "smtp.gmail.com", "smtp_port": 587,
        "smtp_username": "owner@gmail.com", "smtp_password": "app-password-123",
        "smtp_from": "owner@gmail.com", "notify_email_to": "owner@gmail.com",
        "smtp_use_tls": True})
    assert r.status_code == 200, r.text
    assert r.json()["has_smtp_password"] is True
    assert "app-password-123" not in r.text
    again = client.get("/api/v1/admin/agent/control/notifications")
    assert "app-password-123" not in again.text
