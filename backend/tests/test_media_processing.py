import inspect
import io
from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine
from sqlalchemy.orm import Session as OrmSession
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api import media as media_api
from app.api.deps import get_db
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
        with TestClient(app, raise_server_exceptions=False) as c:
            c.post("/api/v1/auth/login", json={"email": "admin@example.com", "password": "a-very-strong-test-password"})
            c.headers["X-CSRF-Protection"] = "1"
            yield c
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def _animated(fmt: str, size=(64, 64)) -> bytes:
    frames = [Image.new("RGBA", size, color) for color in [(255, 0, 0, 255), (0, 255, 0, 255), (0, 0, 255, 255)]]
    out = io.BytesIO()
    frames[0].save(out, format=fmt, save_all=True, append_images=frames[1:], duration=100, loop=0)
    return out.getvalue()


def test_upload_endpoint_runs_off_event_loop():
    assert not inspect.iscoroutinefunction(media_api.upload_media)


def test_transparent_png_webp_variants_keep_alpha():
    image = Image.new("RGBA", (1200, 100), (255, 0, 0, 0))
    out = io.BytesIO()
    image.save(out, format="PNG")
    _, _, _, variants = media_api._sanitize_image(out.getvalue(), ".png")
    assert variants
    with Image.open(io.BytesIO(variants[0][1])) as variant:
        assert variant.convert("RGBA").getpixel((0, 0))[3] == 0


@pytest.mark.parametrize("fmt,ext", [("GIF", ".gif"), ("WEBP", ".webp")])
def test_animated_images_keep_all_frames(fmt, ext):
    sanitized, _, _, _ = media_api._sanitize_image(_animated(fmt), ext)
    with Image.open(io.BytesIO(sanitized)) as image:
        assert getattr(image, "n_frames", 1) == 3


def test_total_pixels_across_frames_are_bounded(monkeypatch):
    monkeypatch.setattr(media_api, "MAX_IMAGE_PIXELS", 64 * 64 * 2)
    with pytest.raises(Exception) as exc:
        media_api._sanitize_image(_animated("GIF"), ".gif")
    assert getattr(exc.value, "status_code", None) == 413


def test_failed_commit_removes_written_files(client, tmp_path, monkeypatch):
    original_commit = OrmSession.commit
    calls = {"count": 0}

    def failing_commit(self):
        calls["count"] += 1
        raise RuntimeError("commit failed")

    monkeypatch.setattr(OrmSession, "commit", failing_commit)
    image = Image.new("RGB", (1200, 100), (10, 20, 30))
    out = io.BytesIO()
    image.save(out, format="PNG")
    response = client.post("/api/v1/admin/media/upload", files={"file": ("wide.png", out.getvalue(), "image/png")})
    monkeypatch.setattr(OrmSession, "commit", original_commit)
    assert response.status_code == 500
    assert calls["count"] >= 1
    assert list(tmp_path.iterdir()) == []


def test_animated_webp_variants_keep_all_frames():
    _, _, _, variants = media_api._sanitize_image(_animated("WEBP", (1200, 100)), ".webp")
    assert variants
    with Image.open(io.BytesIO(variants[0][1])) as variant:
        assert getattr(variant, "n_frames", 1) == 3
