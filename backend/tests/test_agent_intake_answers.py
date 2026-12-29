import pytest
from fastapi.testclient import TestClient

from app import models  # noqa: F401
from app.db.base import Base
from app.db.session import SessionLocal, engine
from app.main import app
from app.models import AgentLead, RateLimitHit
from app.services import agent as svc

Base.metadata.create_all(bind=engine)


@pytest.fixture(autouse=True)
def _clear_agent_rate_limits():
    # Integration cases share one test-client IP and one database with the
    # rest of the suite; do not consume the suite-wide message budget.
    db = SessionLocal()
    try:
        db.query(RateLimitHit).filter(
            RateLimitHit.scope.in_(
                ("agent_session", "agent_message_ip", "agent_message_session"))
        ).delete(synchronize_session=False)
        db.commit()
    finally:
        db.close()
    yield
    db = SessionLocal()
    try:
        db.query(RateLimitHit).filter(
            RateLimitHit.scope.in_(
                ("agent_session", "agent_message_ip", "agent_message_session"))
        ).delete(synchronize_session=False)
        db.commit()
    finally:
        db.close()


def _session(client, lang="ar"):
    r = client.post("/api/v1/public/agent/session", json={"language": lang})
    assert r.status_code == 200, r.text
    return r.json()["session_token"]


def _msg(client, token, content):
    r = client.post("/api/v1/public/agent/message",
                    json={"session_token": token, "content": content})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.mark.parametrize("text", [
    "من شهرين", "ما بعرف", "مش محدد", "شو ما كان الوقت مناسب",
    "do a website for my shop", "when possible", "not sure",
    "من الصفر بدي موقع", "ما عندي موعد ثابت", "شو ما كان نوعه موقع",
    "do it next month", "when ready",
])
def test_free_text_answers_are_not_questions(text):
    assert svc.is_question(text) is False


@pytest.mark.parametrize("text", [
    "شو هي خدمات إيبان", "كيف بيشتغل إيبان", "متى بيقدر يبدأ",
    "هل عندك خبرة بتطوير الويب", "من وين بيشتغل إيبان",
    "what services does Eban offer", "how does Eban work",
    "when can he start", "do you offer RAG systems",
    "can you explain your process",
])
def test_real_questions_are_still_questions(text):
    assert svc.is_question(text) is True


@pytest.mark.parametrize("text,expected", [
    ("رقمي 0599123456", "0599123456"),
    ("تواصل معي على +970 599 123 456 لو سمحت", "+970599123456"),
    ("my email is a@b.com", "a@b.com"),
    ("write to client@example.com.", "client@example.com"),
    ("مش وسيلة تواصل", None),
])
def test_contact_extraction_from_sentence(text, expected):
    assert svc.extract_contact(text) == expected


def test_intake_accepts_answers_starting_with_question_words_and_extracts_contact(monkeypatch):
    import app.api.agent as agent_api
    monkeypatch.setattr(agent_api, "enqueue_owner", lambda db, s, b: True)
    with TestClient(app) as client:
        token = _session(client, "ar")
        _msg(client, token, "بدي أطلب مشروع")
        assert "تواصل" in _msg(client, token, "ما اسمي أحمد")["reply"]
        assert "نوع الطلب" in _msg(client, token, "رقمي 0599123456")["reply"]
        assert "الهدف" in _msg(client, token, "شو ما كان نوعه موقع")["reply"]
        assert "الجدول" in _msg(client, token, "do a website for my shop")["reply"]
        summary = _msg(client, token, "من شهرين")["reply"]
        assert "0599123456" in summary
        assert "do a website for my shop" in summary
        assert "من شهرين" in summary
        assert "هل أرسله" in summary


def test_timeline_unknown_is_valid(monkeypatch):
    import app.api.agent as agent_api
    monkeypatch.setattr(agent_api, "enqueue_owner", lambda db, s, b: True)
    with TestClient(app) as client:
        token = _session(client, "ar")
        _msg(client, token, "بدي أطلب مشروع")
        _msg(client, token, "عميل")
        _msg(client, token, "my email is client@example.com")
        _msg(client, token, "مشروع جديد")
        _msg(client, token, "موقع لمتجري")
        summary = _msg(client, token, "ما بعرف")["reply"]
        assert "ما بعرف" in summary and "هل أرسله" in summary


def test_question_at_confirmation_is_answered_then_summary_repeated(monkeypatch):
    import app.api.agent as agent_api
    monkeypatch.setattr(agent_api, "enqueue_owner", lambda db, s, b: True)
    with TestClient(app) as client:
        token = _session(client, "en")
        _msg(client, token, "I want to request a project")
        _msg(client, token, "Client")
        _msg(client, token, "client@example.com")
        _msg(client, token, "new project")
        _msg(client, token, "shop website")
        _msg(client, token, "when possible")
        reply = _msg(client, token, "what services does Eban offer")["reply"]
        assert "Shall I send it to Eban?" in reply
        assert "shop website" in reply


def test_third_invalid_contact_is_stored_and_lead_marked_partial(monkeypatch):
    import app.api.agent as agent_api
    monkeypatch.setattr(agent_api, "enqueue_owner", lambda db, s, b: True)
    with TestClient(app) as client:
        token = _session(client, "ar")
        _msg(client, token, "بدي أطلب مشروع")
        _msg(client, token, "عميل جزئي")
        assert "مش صحيحة" in _msg(client, token, "لسا ما قررت")["reply"]
        assert "مش صحيحة" in _msg(client, token, "تواصل معي هون")["reply"]
        assert "نوع الطلب" in _msg(client, token, "ما عندي وسيلة تانية")["reply"]
        _msg(client, token, "مشروع جديد")
        _msg(client, token, "موقع")
        _msg(client, token, "مش محدد")
        done = _msg(client, token, "نعم")
        assert done["lead_created"] is True
    db = SessionLocal()
    try:
        lead = db.query(AgentLead).order_by(AgentLead.id.desc()).first()
        assert lead.contact == "ما عندي وسيلة تانية"
        assert lead.seriousness == "partial"
    finally:
        db.close()


@pytest.mark.parametrize("field,text", [
    ("name", "من عائلة طبيل"), ("name", "ما عندي لقب، أحمد"),
    ("name", "شو ما كان الاسم أحمد"), ("name", "Doaa Ahmad"),
    ("name", "When Ahmad"),
    ("request_type", "من الصفر مشروع"), ("request_type", "ما بعرف نوعه"),
    ("request_type", "شو ما كان نوعه موقع"), ("request_type", "do a website"),
    ("request_type", "when ready, consultation"),
    ("description", "من متجري بدي أبيع"), ("description", "ما عندي نظام حالياً"),
    ("description", "شو ما كان الحل المهم يشتغل"),
    ("description", "do a website for my shop"),
    ("description", "when customers order, notify me"),
    ("timeline", "من شهرين"), ("timeline", "ما بعرف"),
    ("timeline", "شو ما كان الوقت"), ("timeline", "do it next month"),
    ("timeline", "when possible"),
])
def test_every_field_accepts_free_text_starting_with_question_words(field, text):
    assert field in svc.INTAKE_FIELDS
    assert svc.is_question(text) is False


def test_third_question_is_stored_partial_instead_of_reasking(monkeypatch):
    import app.api.agent as agent_api
    monkeypatch.setattr(agent_api, "enqueue_owner", lambda db, s, b: True)
    with TestClient(app) as client:
        token = _session(client, "en")
        _msg(client, token, "I want to request a project")
        first = _msg(client, token, "what services does Eban offer")["reply"]
        second = _msg(client, token, "how does Eban work")["reply"]
        third = _msg(client, token, "where is Eban based?")["reply"]
        assert "name" in first.lower() and "name" in second.lower()
        assert "reach you" in third.lower()
