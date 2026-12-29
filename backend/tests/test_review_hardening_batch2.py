"""Batch 2 (review 2026-12-28, Priority-1 item 7): admin counters.

The Pages admin header shows Total / Published / In navigation. The list
endpoint total is filtered and its items hold one page, so the header reads
the dashboard counts; that requires a navigation_pages count (published +
show_in_navigation, excluding soft-deleted) alongside pages/published_pages.
Unread messages likewise come from counts.unread_messages, asserted here so
the frontend contract is pinned.
"""
from collections.abc import Generator
from datetime import UTC, datetime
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
from app.models import AdminUser, ContactMessage, CustomPage


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient, None, None]:
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    Base.metadata.create_all(bind=engine)

    def override_get_db():
        db = SessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with SessionLocal() as db:
        db.add(AdminUser(email="admin@example.com", password_hash=hash_password("a-very-strong-test-password")))
        db.add_all([
            # Counts toward pages + published_pages + navigation_pages.
            CustomPage(slug="nav", title="Nav", status="published", show_in_navigation=True),
            # Published but hidden from navigation.
            CustomPage(slug="hidden", title="Hidden", status="published", show_in_navigation=False),
            # Draft flagged for navigation: not visible until published.
            CustomPage(slug="draft-nav", title="Draft", status="draft", show_in_navigation=True),
            # Soft-deleted published nav page: excluded from every count.
            CustomPage(slug="gone", title="Gone", status="published", show_in_navigation=True,
                       deleted_at=datetime.now(UTC)),
        ])
        db.add_all([
            ContactMessage(name="A", email="a@example.com", subject="s", message="m", status="unread"),
            ContactMessage(name="B", email="b@example.com", subject="s", message="m", status="unread"),
            ContactMessage(name="C", email="c@example.com", subject="s", message="m", status="read"),
        ])
        db.commit()
    try:
        with TestClient(app) as test_client:
            login = test_client.post("/api/v1/auth/login", json={
                "email": "admin@example.com", "password": "a-very-strong-test-password"})
            assert login.status_code == 200
            test_client.headers["X-CSRF-Protection"] = "1"
            yield test_client
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_dashboard_counts_pages_published_navigation_and_unread(client: TestClient):
    response = client.get("/api/v1/admin/dashboard")
    assert response.status_code == 200
    counts = response.json()["counts"]
    assert counts["pages"] == 3
    assert counts["published_pages"] == 2
    assert counts["navigation_pages"] == 1
    assert counts["unread_messages"] == 2
