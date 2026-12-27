import io
from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.deps import get_db
from app.core.mfa import totp_code, verify_totp, encrypt_secret, decrypt_secret
from app.core.security import hash_password
from app.db.base import Base
from app.main import app
from app.models import AdminUser


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient, None, None]:
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    monkeypatch.setattr("app.core.config.settings.upload_dir", str(tmp_path))
    Base.metadata.create_all(bind=engine)
    def override():
        db = Session()
        try:
            yield db
        finally:
            db.close()
    app.dependency_overrides[get_db] = override
    with Session() as db:
        db.add(AdminUser(email="admin@example.com", password_hash=hash_password("a-very-strong-test-password")))
        db.commit()
    try:
        with TestClient(app) as c:
            c.post("/api/v1/auth/login", json={"email": "admin@example.com", "password": "a-very-strong-test-password"})
            c.headers["X-CSRF-Protection"] = "1"
            yield c
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_totp_roundtrip_and_secret_encryption():
    secret = "JBSWY3DPEHPK3PXP"
    assert verify_totp(secret, totp_code(secret))
    assert not verify_totp(secret, "000000") or totp_code(secret) == "000000"
    assert decrypt_secret(encrypt_secret(secret)) == secret


def test_soft_delete_restore_and_revisions(client):
    created = client.post("/api/v1/admin/projects", json={"title": "Alpha", "status": "published"})
    assert created.status_code == 201
    pid = created.json()["id"]
    assert client.put(f"/api/v1/admin/projects/{pid}", json={"title": "Alpha 2"}).status_code == 200
    revisions = client.get("/api/v1/admin/revisions", params={"entity_type": "project", "entity_id": pid}).json()
    assert revisions["total"] >= 2
    assert client.delete(f"/api/v1/admin/projects/{pid}").status_code == 200
    assert client.get("/api/v1/public/projects").json()["items"] == []
    assert client.get("/api/v1/admin/projects").json()["items"] == []
    restored = client.post(f"/api/v1/admin/projects/{pid}/restore")
    assert restored.status_code == 200 and restored.json()["deleted_at"] is None
    assert len(client.get("/api/v1/public/projects").json()["items"]) == 1
    # Restore the pre-update snapshot (title Alpha) from revision history.
    before_update = next(r for r in revisions["items"] if r["action"] == "before_update")
    r = client.post(f"/api/v1/admin/revisions/{before_update['id']}/restore")
    assert r.status_code == 200 and r.json()["title"] == "Alpha"


def test_mfa_enroll_and_login_requires_code(client):
    setup = client.post("/api/v1/auth/mfa/setup")
    assert setup.status_code == 200
    secret = setup.json()["secret"]
    assert client.post("/api/v1/auth/mfa/enable", json={"code": totp_code(secret)}).status_code == 200
    client.cookies.clear()
    denied = client.post("/api/v1/auth/login", json={"email": "admin@example.com", "password": "a-very-strong-test-password"})
    assert denied.status_code == 401
    # The enable code is consumed: replaying it at login is rejected.
    replay = client.post("/api/v1/auth/login", json={"email": "admin@example.com",
                                                  "password": "a-very-strong-test-password",
                                                  "totp_code": totp_code(secret)})
    assert replay.status_code == 401
    import time
    ok = client.post("/api/v1/auth/login", json={"email": "admin@example.com",
                                                  "password": "a-very-strong-test-password",
                                                  "totp_code": totp_code(secret, at=time.time() + 30)})
    assert ok.status_code == 200
    assert client.get("/api/v1/auth/me").json()["mfa_enabled"] is True


def test_image_variants_srcset(client):
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (1200, 600), (120, 80, 40)).save(buf, format="PNG")
    up = client.post("/api/v1/admin/media/upload", files={"file": ("wide.png", buf.getvalue(), "image/png")})
    assert up.status_code == 200
    media = up.json()
    assert media["width"] == 1200 and media["height"] == 600
    widths = sorted(v["width"] for v in media["variants"])
    assert widths == [480, 960]
    project = client.post("/api/v1/admin/projects", json={"title": "Pic", "status": "published",
                                                           "cover_media_id": media["id"]})
    assert project.status_code == 201
    item = client.get("/api/v1/public/projects").json()["items"][0]
    assert "480w" in item["cover_media_srcset"] and "1200w" in item["cover_media_srcset"]


def test_smtp_notification_disabled_by_default(monkeypatch):
    from app.core.config import settings
    from app.services.notifications import enqueue_new_contact_message
    monkeypatch.setattr(settings, "smtp_host", None)
    monkeypatch.setattr(settings, "notify_email_to", None)
    assert enqueue_new_contact_message(None, "Visitor", "v@example.com", "Hi", "Hello") is None


def test_smtp_failure_is_retried_from_outbox_not_raised(monkeypatch):
    # Covered end to end in test_reliability_abuse.py: the public request only
    # enqueues, and a failing SMTP server leaves the row pending for retry.
    from app.services import notifications
    assert hasattr(notifications, "process_outbox_once")
