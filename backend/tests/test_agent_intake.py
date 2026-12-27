import pytest
from fastapi.testclient import TestClient

from app.db.base import Base
from app.db.session import SessionLocal, engine
from app import models  # noqa: F401
from app.main import app
from app.models import AgentLead
from app.services import agent as svc

Base.metadata.create_all(bind=engine)


def _session(client, lang="ar"):
    r = client.post("/api/v1/public/agent/session", json={"language": lang})
    assert r.status_code == 200, r.text
    return r.json()["session_token"]


def _msg(client, token, content):
    r = client.post("/api/v1/public/agent/message",
                    json={"session_token": token, "content": content})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.mark.parametrize("text,expected", [
    ("نعم.", "yes"), ("نَعَم!", "yes"), ("أيوه،", "yes"), ("yes.", "yes"),
    ("لا.", "no"), ("لأ", "no"), ("no!", "no"), ("مش متأكد", "unclear"),
    ("maybe", "unclear"), ("عدّل الاسم", "unclear"),
])
def test_confirmation_table(text, expected):
    assert svc.confirmation(text) == expected


@pytest.mark.parametrize("text,expected", [
    ("شو آخر مشروع عملته؟", False),
    ("what did he build?", False),
    ("I am not ready to hire yet", False),
    ("مش جاهز أوظفه هلقيت", False),
    ("بدي أطلب مشروع", True),
    ("I want to request a project", True),
    ("I want to hire Eban", True),
])
def test_wants_intake_table(text, expected):
    assert svc.wants_intake(text) is expected


@pytest.mark.parametrize("data,fit,priority", [
    ({"name": "A", "contact": "a@gmail.com", "request_type": "website",
      "description": "landing page", "timeline": "not urgent"}, "review", "normal"),
    ({"name": "A", "contact": "a@example.com", "request_type": "AI project",
      "description": "RAG system", "timeline": "urgent"}, "in_scope", "urgent"),
    ({"name": "AI Fan", "contact": "ai@example.com", "request_type": "website",
      "description": "landing page", "timeline": "month"}, "review", "normal"),
    ({"name": "A", "contact": "a@example.com", "request_type": "مشروع",
      "description": "نظام ذكاء اصطناعي", "timeline": "مش عاجل"}, "in_scope", "high"),
])
def test_classify_table(data, fit, priority):
    result = svc.classify(data)
    assert result["fit"] == fit
    assert result["priority"] == priority


def test_full_intake_arabic_keeps_language_validates_contact_and_confirms_with_period(monkeypatch):
    import app.api.agent as agent_api
    monkeypatch.setattr(agent_api, "enqueue_owner", lambda db, s, b: True)
    with TestClient(app) as client:
        token = _session(client, "ar")
        assert "اسمك" in _msg(client, token, "بدي أطلب مشروع")["reply"]
        _msg(client, token, "عميل عربي")
        bad = _msg(client, token, "مش وسيلة تواصل")
        assert bad["language"] == "ar" and "إيميل" in bad["reply"]
        contact = _msg(client, token, "client@gmail.com")
        assert contact["language"] == "ar" and "نوع الطلب" in contact["reply"]
        _msg(client, token, "مشروع جديد")
        _msg(client, token, "نظام RAG للمستندات")
        summary = _msg(client, token, "مش عاجل")["reply"]
        assert "هل أرسله" in summary
        unclear = _msg(client, token, "مش متأكد")
        assert unclear["lead_created"] is False and "هل أرسله" in unclear["reply"]
        edit = _msg(client, token, "عدّل الاسم: عميل محدث")
        assert "عميل محدث" in edit["reply"] and "هل أرسله" in edit["reply"]
        done = _msg(client, token, "نعم.")
        assert done["lead_created"] is True and done["language"] == "ar"
    db = SessionLocal()
    try:
        lead = db.query(AgentLead).order_by(AgentLead.id.desc()).first()
        assert lead.name == "عميل محدث"
        assert lead.priority != "urgent"
    finally:
        db.close()


def test_full_intake_english_cancel_question_and_invalid_contact(monkeypatch):
    import app.api.agent as agent_api
    monkeypatch.setattr(agent_api, "enqueue_owner", lambda db, s, b: True)
    with TestClient(app) as client:
        token = _session(client, "en")
        assert "name" in _msg(client, token, "I want to request a project")["reply"].lower()
        question = _msg(client, token, "What services does Eban offer?")
        assert "name" in question["reply"].lower()
        _msg(client, token, "English Client")
        bad = _msg(client, token, "not-a-contact")
        assert "email" in bad["reply"].lower()
        _msg(client, token, "+970 599 123 456")
        _msg(client, token, "new project")
        _msg(client, token, "FastAPI backend")
        summary = _msg(client, token, "not urgent")["reply"]
        assert "Shall I send" in summary
        cancelled = _msg(client, token, "cancel")
        assert cancelled["lead_created"] is False
        assert "nothing was sent" in cancelled["reply"].lower()


def test_cancel_during_intake_arabic(monkeypatch):
    import app.api.agent as agent_api
    monkeypatch.setattr(agent_api, "enqueue_owner", lambda db, s, b: True)
    with TestClient(app) as client:
        token = _session(client, "ar")
        _msg(client, token, "بدي أطلب مشروع")
        reply = _msg(client, token, "إلغاء")["reply"]
        assert "ما أرسلت" in reply
