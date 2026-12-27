import base64
from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.deps import get_db
from app.core.config import Settings
from app.core.security import hash_password
from app.db.base import Base
from app.main import app
from app.models import AdminUser, Profile, WebsiteSetting

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAIAAAD91JpzAAAAFklEQVR4nGM8kWLEwMDAxMDAwMDAAAARKAFipiAqoAAAAABJRU5ErkJggg==")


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
        db.add(Profile(display_name="Owner", phone="+970-000-0000", email="owner@example.com"))
        db.add(WebsiteSetting(key="general", value={"website_title": "Site", "internal_note": "secret-ish"}))
        db.add(WebsiteSetting(key="private", value={"api_key": "should-not-leak"}))
        db.commit()
    try:
        with TestClient(app) as c:
            yield c
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def _login(client):
    r = client.post("/api/v1/auth/login", json={"email": "admin@example.com", "password": "a-very-strong-test-password"})
    assert r.status_code == 200
    return r


def test_public_api_allowlist_hides_phone_and_private_settings(client):
    profile = client.get("/api/v1/public/profile").json()
    assert profile["display_name"] == "Owner"
    assert "phone" not in profile
    settings = client.get("/api/v1/public/settings").json()
    assert settings == {"general": {"website_title": "Site"}}


def test_unsafe_links_rejected_and_csrf_required(client):
    _login(client)
    # No CSRF header yet.
    r = client.post("/api/v1/admin/projects", json={"title": "X", "github_url": "https://example.com"})
    assert r.status_code == 403
    client.headers["X-CSRF-Protection"] = "1"
    r = client.post("/api/v1/admin/projects", json={"title": "X", "github_url": "javascript:alert(1)"})
    assert r.status_code == 422
    r = client.post("/api/v1/admin/projects", json={"title": "X", "github_url": "https://example.com/repo", "status": "published"})
    assert r.status_code == 201
    items = client.get("/api/v1/public/projects").json()["items"]
    assert items and "description" not in items[0]


def test_logout_invalidates_token(client):
    _login(client)
    client.headers["X-CSRF-Protection"] = "1"
    assert client.get("/api/v1/admin/dashboard").status_code == 200
    cookie = client.cookies.get("portfolio_admin")
    assert client.post("/api/v1/auth/logout").status_code == 200
    client.cookies.set("portfolio_admin", cookie)
    assert client.get("/api/v1/admin/dashboard").status_code == 401


def test_settings_schema_and_media_validation(client):
    _login(client)
    client.headers["X-CSRF-Protection"] = "1"
    assert client.put("/api/v1/admin/settings", json={"general": {"website_title": "T"}, "evil": {}}).status_code == 422
    assert client.put("/api/v1/admin/settings", json={"seo": {"canonical_url": "javascript:alert(1)"}}).status_code == 422
    assert client.put("/api/v1/admin/settings", json={"general": {"website_title": "T", "allow_arabic": False}}).status_code == 200
    assert "/ar/" not in client.get("/sitemap.xml").text
    bad = client.post("/api/v1/admin/media/upload", files={"file": ("fake.png", b"\x89PNG\r\n\x1a\nnot-an-image", "image/png")})
    assert bad.status_code == 415
    good = client.post("/api/v1/admin/media/upload", files={"file": ("ok.png", PNG, "image/png")})
    assert good.status_code == 200
    assert client.post("/api/v1/admin/projects", json={"title": "Y", "cover_media_id": 99999}).status_code == 422


def test_config_validation():
    with pytest.raises(Exception):
        Settings(environment="prodution")
    with pytest.raises(Exception):
        Settings(environment="production", secret_key="x" * 40, cookie_secure=False)
    with pytest.raises(Exception):
        Settings(cookie_samesite="sometimes")
    with pytest.raises(Exception):
        Settings(admin_password="short")
