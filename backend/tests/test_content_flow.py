from collections.abc import Generator
from pathlib import Path

import base64

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.deps import get_db
from app.core.security import hash_password
from app.core.config import settings
from app.db.base import Base
from app.main import app
from app.models import AdminUser, CustomPage


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient, None, None]:
    test_engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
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
        db.add(AdminUser(email="admin@example.com", password_hash=hash_password("a-very-strong-test-password")))
        db.commit()

    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()
        test_engine.dispose()


def test_admin_can_publish_content_and_public_api_only_exposes_published(client: TestClient):
    unauthorized = client.get("/api/v1/admin/projects")
    assert unauthorized.status_code == 401

    contact = client.post(
        "/api/v1/public/contact",
        json={"name": "Portfolio Visitor", "email": "visitor@example.com", "subject": "Hello", "message": "I would like to discuss a software project."},
    )
    assert contact.status_code == 200
    for attempt in range(4):
        repeated = client.post(
            "/api/v1/public/contact",
            json={"name": f"Portfolio Visitor {attempt}", "email": "visitor@example.com", "subject": "Hello", "message": "This is a repeated test message for rate limiting."},
        )
        assert repeated.status_code == 200
    blocked_contact = client.post(
        "/api/v1/public/contact",
        json={"name": "Blocked Visitor", "email": "visitor@example.com", "subject": "Hello", "message": "This request should hit the rate limiter."},
    )
    assert blocked_contact.status_code == 429

    login = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@example.com", "password": "a-very-strong-test-password"},
    )
    assert login.status_code == 200
    client.headers["X-CSRF-Protection"] = "1"

    upload = client.post(
        "/api/v1/admin/media/upload",
        files={"file": ("small-test.png", base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAIAAAD91JpzAAAAFklEQVR4nGM8kWLEwMDAxMDAwMDAAAARKAFipiAqoAAAAABJRU5ErkJggg=="), "image/png")},
    )
    assert upload.status_code == 200
    media_id = upload.json()["id"]
    alt_update = client.patch(f"/api/v1/admin/media/{media_id}", json={"alt_text": "A sample engineering diagram"})
    assert alt_update.status_code == 200
    assert alt_update.json()["alt_text"] == "A sample engineering diagram"

    published = client.post(
        "/api/v1/admin/projects",
        json={"title": "Portfolio API Example", "title_ar": "مشروع محفظة تجريبي", "status": "published", "technologies": ["FastAPI"]},
    )
    assert published.status_code == 201
    assert published.json()["slug"] == "portfolio-api-example"

    arabic = client.post(
        "/api/v1/admin/projects",
        json={"title": "مشروع ذكاء اصطناعي", "status": "draft"},
    )
    assert arabic.status_code == 201
    assert arabic.json()["slug"] == "مشروع-ذكاء-اصطناعي"

    draft = client.post(
        "/api/v1/admin/projects",
        json={"title": "Private Draft Example", "status": "draft"},
    )
    assert draft.status_code == 201

    public_projects = client.get("/api/v1/public/projects")
    assert public_projects.status_code == 200
    public_payload = public_projects.json()
    assert public_payload["total"] == 1
    titles = [item["title"] for item in public_payload["items"]]
    assert "Portfolio API Example" in titles
    assert "Private Draft Example" not in titles
    assert "Other" in public_payload["categories"]
    arabic_search = client.get("/api/v1/public/projects", params={"search": "مشروع محفظة"})
    assert arabic_search.status_code == 200
    assert arabic_search.json()["total"] == 1

    paginated = client.get("/api/v1/public/projects", params={"page": 1, "page_size": 1})
    assert paginated.status_code == 200
    assert paginated.json()["page"] == 1
    assert paginated.json()["page_size"] == 1

    case_study = client.put(
        f"/api/v1/admin/projects/{published.json()['id']}",
        json={"title": "Portfolio API Example", "status": "published", "problem_ar": "مشكلة تجريبية", "contribution": "Implemented API endpoints", "results": "Verified integration tests"},
    )
    assert case_study.status_code == 200
    assert case_study.json()["contribution"] == "Implemented API endpoints"

    profile_update = client.put("/api/v1/admin/profile", json={"display_name": "Portfolio Owner", "headline": "Software Engineer"})
    assert profile_update.status_code == 200
    public_profile = client.get("/api/v1/public/profile")
    assert public_profile.json()["display_name"] == "Portfolio Owner"

    messages = client.get("/api/v1/admin/messages")
    assert messages.status_code == 200
    assert messages.json()["total"] == 5
    message_id = messages.json()["items"][0]["id"]
    status_update = client.patch(f"/api/v1/admin/messages/{message_id}", params={"status": "read"})
    assert status_update.status_code == 200
    assert status_update.json()["status"] == "read"

    # Custom pages support drafts, preview-ready blocks, publication and navigation.
    custom_draft = client.post("/api/v1/admin/pages", json={
        "title": "Engineering Services", "title_ar": "الخدمات الهندسية",
        "status": "draft", "show_in_navigation": True,
        "blocks": [
            {"type": "heading", "title": "What I build", "title_ar": "ما أبنيه", "level": 2},
            {"type": "text", "content": "Backend and AI systems.", "content_ar": "أنظمة خلفية وذكاء اصطناعي."},
            {"type": "button", "label": "Contact", "label_ar": "تواصل", "url": "/en/contact"},
            {"type": "image", "media_id": media_id, "alt_text": "Architecture diagram"},
        ],
    })
    assert custom_draft.status_code == 201
    custom_slug = custom_draft.json()["slug"]
    assert client.get(f"/api/v1/public/pages/{custom_slug}").status_code == 404
    assert client.get("/api/v1/public/pages/navigation").json()["total"] == 0
    published_page = client.put(f"/api/v1/admin/pages/{custom_draft.json()['id']}", json={
        "title": "Engineering Services", "title_ar": "الخدمات الهندسية",
        "slug": custom_slug, "status": "published", "show_in_navigation": True,
        "navigation_label": "Services", "navigation_label_ar": "الخدمات", "navigation_order": 1,
        "blocks": custom_draft.json()["blocks"],
        "seo_title": "Engineering Services", "seo_description": "Engineering and software services.",
    })
    assert published_page.status_code == 200
    public_page = client.get(f"/api/v1/public/pages/{custom_slug}")
    assert public_page.status_code == 200
    assert public_page.json()["blocks"][0]["title_ar"] == "ما أبنيه"
    assert public_page.json()["blocks"][3]["media_url"]
    assert public_page.json()["blocks"][3]["media_alt"] == "A sample engineering diagram"
    assert client.delete(f"/api/v1/admin/media/{media_id}").status_code == 409
    navigation = client.get("/api/v1/public/pages/navigation")
    assert navigation.status_code == 200 and navigation.json()["total"] == 1
    sitemap = client.get("/sitemap.xml").text
    assert f"/en/pages/{custom_slug}" in sitemap
    unsafe_page = client.post("/api/v1/admin/pages", json={"title": "Unsafe", "blocks": [{"type": "button", "url": "javascript:alert(1)"}]})
    assert unsafe_page.status_code == 422
    missing_image = client.post("/api/v1/admin/pages", json={"title": "Missing media", "blocks": [{"type": "image", "media_id": 99999}]})
    assert missing_image.status_code == 422

    dashboard = client.get("/api/v1/admin/dashboard")
    assert dashboard.status_code == 200
    assert dashboard.json()["counts"]["projects"] == 3
    assert dashboard.json()["counts"]["pages"] == 1
    assert 0 <= dashboard.json()["profile_completion"]["percentage"] <= 100
    assert dashboard.json()["profile_completion"]["total"] >= 5

    password_change = client.post(
        "/api/v1/auth/change-password",
        json={"current_password": "a-very-strong-test-password", "new_password": "an-even-stronger-new-password"},
    )
    assert password_change.status_code == 200
    assert client.get("/api/v1/admin/dashboard").status_code == 401
