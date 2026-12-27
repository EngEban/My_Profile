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
from app.models import AdminUser, AgentLead, AgentSession, ContactMessage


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
        session = AgentSession(token_hash="test-token-hash", language="en", mode="submitted", state={})
        db.add(session)
        db.flush()
        for i in range(25):
            db.add(AgentLead(session_id=session.id, name=f"Lead {i}", contact="x@example.com",
                             request_type="web", description="d", status="new"))
            db.add(ContactMessage(name=f"Visitor {i}", email="v@example.com",
                                  subject="Hi", message="hello", status="unread"))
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


def test_deleted_filter_lists_only_deleted_and_restore_works(client: TestClient):
    created = client.post("/api/v1/admin/projects", json={"title": "Task8 Project", "status": "draft"})
    assert created.status_code == 201
    project_id = created.json()["id"]
    assert client.delete(f"/api/v1/admin/projects/{project_id}").status_code == 200

    active = client.get("/api/v1/admin/projects").json()
    assert all(item["id"] != project_id for item in active["items"])
    deleted = client.get("/api/v1/admin/projects", params={"deleted": True}).json()
    assert [item["id"] for item in deleted["items"]] == [project_id]
    assert deleted["total"] == 1

    restored = client.post(f"/api/v1/admin/projects/{project_id}/restore")
    assert restored.status_code == 200
    assert client.get("/api/v1/admin/projects", params={"deleted": True}).json()["total"] == 0


def test_revision_list_and_restore(client: TestClient):
    created = client.post("/api/v1/admin/projects", json={"title": "Original", "status": "draft"})
    project_id = created.json()["id"]
    updated = client.put(f"/api/v1/admin/projects/{project_id}",
                         json={"title": "Changed", "status": "draft"})
    assert updated.status_code == 200
    revisions = client.get("/api/v1/admin/revisions",
                           params={"entity_type": "project", "entity_id": project_id}).json()
    assert revisions["total"] >= 2
    before_update = next(r for r in revisions["items"] if r["action"] == "before_update")
    restored = client.post(f"/api/v1/admin/revisions/{before_update['id']}/restore")
    assert restored.status_code == 200
    assert restored.json()["title"] == "Original"


def test_leads_pagination_reports_true_total(client: TestClient):
    page1 = client.get("/api/v1/admin/agent/leads", params={"page": 1, "page_size": 10}).json()
    assert page1["total"] == 25
    assert page1["page"] == 1 and page1["page_size"] == 10
    assert len(page1["items"]) == 10
    page3 = client.get("/api/v1/admin/agent/leads", params={"page": 3, "page_size": 10}).json()
    assert len(page3["items"]) == 5
    ids = {i["id"] for i in page1["items"]}
    assert ids.isdisjoint({i["id"] for i in page3["items"]})


def test_messages_pagination_and_deleted_filter(client: TestClient):
    page2 = client.get("/api/v1/admin/messages", params={"page": 2, "page_size": 10}).json()
    assert page2["total"] == 25 and len(page2["items"]) == 10
    message_id = page2["items"][0]["id"]
    assert client.delete(f"/api/v1/admin/messages/{message_id}").status_code == 200
    deleted = client.get("/api/v1/admin/messages", params={"deleted": True}).json()
    assert [item["id"] for item in deleted["items"]] == [message_id]
    assert client.post(f"/api/v1/admin/messages/{message_id}/restore").status_code == 200
