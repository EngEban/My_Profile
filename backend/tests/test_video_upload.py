import io
from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.deps import get_db
from app.core.security import hash_password
from app.db.base import Base
from app.main import app
from app.models import AdminUser

MP4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64
WEBM = b"\x1a\x45\xdf\xa3" + b"\x00" * 64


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
        with TestClient(app, raise_server_exceptions=False) as c:
            c.post("/api/v1/auth/login", json={"email": "admin@example.com", "password": "a-very-strong-test-password"})
            c.headers["X-CSRF-Protection"] = "1"
            yield c
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


@pytest.mark.parametrize("name,data,mime", [("demo.mp4", MP4, "video/mp4"), ("demo.webm", WEBM, "video/webm")])
def test_video_upload_accepted(client, name, data, mime):
    r = client.post("/api/v1/admin/media/upload", files={"file": (name, io.BytesIO(data), mime)})
    assert r.status_code == 200, r.text
    assert r.json()["mime_type"] == mime
    assert r.json()["url"].endswith(name.rsplit(".", 1)[1])


@pytest.mark.parametrize("name,data,mime", [
    ("fake.mp4", b"not a video at all........", "video/mp4"),
    ("fake.webm", MP4, "video/webm"),
    ("demo.mov", MP4, "video/quicktime"),
    ("demo.mp4", MP4, "application/octet-stream"),
])
def test_video_upload_rejects_fake_or_wrong_type(client, name, data, mime):
    r = client.post("/api/v1/admin/media/upload", files={"file": (name, io.BytesIO(data), mime)})
    assert r.status_code == 415


def test_video_size_limit(client, monkeypatch):
    monkeypatch.setattr("app.core.config.settings.max_video_upload_size_mb", 0)
    r = client.post("/api/v1/admin/media/upload", files={"file": ("demo.mp4", io.BytesIO(MP4), "video/mp4")})
    assert r.status_code == 413


def test_project_video_media_served_publicly(client):
    up = client.post("/api/v1/admin/media/upload", files={"file": ("demo.mp4", io.BytesIO(MP4), "video/mp4")})
    media_id = up.json()["id"]
    created = client.post("/api/v1/admin/projects", json={
        "title": "Video Project", "status": "published", "video_media_id": media_id,
        "video_url": "https://youtu.be/abc123XYZ_-"})
    assert created.status_code in (200, 201), created.text
    slug = created.json()["slug"]
    public = client.get(f"/api/v1/public/projects/{slug}")
    assert public.status_code == 200, public.text
    assert public.json()["video_media"].endswith(".mp4")
    # referenced video cannot be deleted
    assert client.delete(f"/api/v1/admin/media/{media_id}").status_code == 409


def test_static_files_range_request(tmp_path):
    (tmp_path / "v.mp4").write_bytes(MP4)
    static_app = FastAPI()
    static_app.mount("/uploads", StaticFiles(directory=str(tmp_path)), name="uploads")
    with TestClient(static_app) as c:
        r = c.get("/uploads/v.mp4", headers={"Range": "bytes=0-9"})
    assert r.status_code == 206
    assert r.headers["content-range"].startswith("bytes 0-9/")


def test_migration_0017_revision_and_chain():
    text = Path("migrations/versions/0017_video_media.py").read_text()
    assert 'revision = "0017_video_media"' in text
    assert 'down_revision = "0016_video_pdf"' in text
    assert len("0017_video_media") <= 32
