from fastapi.testclient import TestClient

from app import models  # noqa: F401 - register test metadata
from app.db.base import Base
from app.db.session import engine
from app.main import app

# Tests prepare their schema explicitly; application startup requires Alembic migrations.
Base.metadata.create_all(bind=engine)


def test_root_and_health():
    with TestClient(app) as client:
        root = client.get("/")
        assert root.status_code == 200
        assert root.headers.get("x-request-id")
        assert client.get("/health").json()["status"] == "ok"
        assert client.get("/health").json()["schema"] == "ready"
        assert "Sitemap:" in client.get("/robots.txt").text
        assert "<urlset" in client.get("/sitemap.xml").text


def test_admin_api_requires_login():
    with TestClient(app) as client:
        response = client.get("/api/v1/admin/dashboard")
        assert response.status_code == 401
