from fastapi.testclient import TestClient

from app import models  # noqa: F401
from app.db.base import Base
from app.db.session import SessionLocal, engine
from app.main import app
from app.models import AgentLead, Project, Skill

Base.metadata.create_all(bind=engine)


def _seed():
    db = SessionLocal()
    try:
        if not db.query(Project).filter(Project.slug == "rag-demo").first():
            db.add(Project(slug="rag-demo", title="Arabic RAG System", title_ar="نظام RAG عربي",
                           excerpt="Retrieval over Arabic documents", status="published",
                           technologies=["Python", "FastAPI", "RAG"]))
        if not db.query(Skill).filter(Skill.name == "FastAPI").first():
            db.add(Skill(name="FastAPI", name_ar="FastAPI", category="Backend"))
        db.commit()
    finally:
        db.close()


def _session(client, lang="ar"):
    r = client.post("/api/v1/public/agent/session", json={"language": lang})
    assert r.status_code == 200, r.text
    return r.json()


def _msg(client, token, content):
    r = client.post("/api/v1/public/agent/message",
                    json={"session_token": token, "content": content})
    assert r.status_code == 200, r.text
    return r.json()


def test_greeting_declares_ai_assistant():
    with TestClient(app) as client:
        data = _session(client)
        assert "الوكيل الذكي" in data["greeting"]
        assert "مش إيبان نفسه" in data["greeting"]
        assert "المهندس الحقيقي إيبان سيتواصل معك في أقرب وقت" in data["greeting"]
        assert "أهميات العمل" in data["greeting"]


def test_owner_notified_when_client_starts_talking(monkeypatch):
    sent = []
    import app.api.agent as agent_api
    monkeypatch.setattr(agent_api, "_enqueue_new_visitor", lambda db, s, b: sent.append(s) or True)
    monkeypatch.setattr(agent_api, "enqueue_owner", lambda db, s, b: sent.append(s) or True)
    with TestClient(app) as client:
        token = _session(client)["session_token"]
        _msg(client, token, "مرحباً")
        _msg(client, token, "شو خدماتك؟")
    assert sent == ["A visitor started talking to your profile agent"]


def test_long_chat_steers_back_to_work_essentials():
    with TestClient(app) as client:
        token = _session(client)["session_token"]
        reply = ""
        for _ in range(6):
            reply = _msg(client, token, "شو خدماتك؟")["reply"]
        assert "خلينا نركز على أهم شي" in reply


def test_knowledge_answer_from_published_content():
    _seed()
    with TestClient(app) as client:
        token = _session(client)["session_token"]
        reply = _msg(client, token, "اعرض مشاريع RAG")["reply"]
        assert "RAG" in reply


def test_forbidden_topic_and_commitment_guardrails(monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "agent_forbidden_topics", "project-x")
    with TestClient(app) as client:
        token = _session(client)["session_token"]
        assert "ما عندي معلومات منشورة" in _msg(client, token, "شو هو project-x؟")["reply"]
        reply = _msg(client, token, "شو سعر المشروع وموعد التسليم؟")["reply"]
        # Category-specific refusal: price wording, no figure/date promised.
        assert "السعر بيحدده إيبان" in reply


def test_full_intake_creates_classified_lead(monkeypatch):
    sent = []
    import app.api.agent as agent_api
    monkeypatch.setattr(agent_api, "_enqueue_new_visitor", lambda db, s, b: sent.append(s) or True)
    monkeypatch.setattr(agent_api, "enqueue_owner", lambda db, s, b: sent.append(s) or True)
    with TestClient(app) as client:
        token = _session(client)["session_token"]
        assert "اسمك" in _msg(client, token, "بدي أطلب مشروع ذكاء اصطناعي عاجل")["reply"]
        _msg(client, token, "عميل تجريبي")
        _msg(client, token, "client@example.com")
        _msg(client, token, "مشروع جديد")
        _msg(client, token, "نظام RAG بـ Python وFastAPI")
        summary = _msg(client, token, "عاجل خلال شهر")["reply"]
        assert "هل أرسله" in summary
        done = _msg(client, token, "نعم")
        assert done["lead_created"] is True
    db = SessionLocal()
    try:
        lead = db.query(AgentLead).order_by(AgentLead.id.desc()).first()
        assert lead.contact == "client@example.com"
        assert lead.priority == "urgent"
        assert lead.fit == "in_scope"
        assert lead.status == "new"
        assert "لا تُرسل تلقائياً" in lead.draft_reply
    finally:
        db.close()
    assert any("started talking" in s for s in sent)
    assert any("classified" in s for s in sent)


def test_admin_agent_requires_login():
    with TestClient(app) as client:
        assert client.get("/api/v1/admin/agent/leads").status_code == 401


def test_persona_prompt_examples_and_retrieval():
    from app.db.session import SessionLocal as SL
    from app.services import agent_brain
    persona = agent_brain.load_persona()
    assert persona["owner"]["name_en"] == "Eban Tbail"
    assert persona["examples"]
    assert persona["owner_to_complete"] == []
    db = SL()
    try:
        chunks = agent_brain.retrieve(db, "بدي نظام RAG للمستندات", "ar")
        assert chunks
        assert any("RAG" in (c["title"] + c["text"]) for c in chunks)
        prompt = agent_brain.build_system_prompt("ar", chunks)
        assert "never claim to be Eban" in prompt
        assert "Never quote or imply a price" in prompt
        assert "Approved knowledge" in prompt
        assert "Do not keep the client chatting with the agent forever" in prompt
        assert "does not need to speak in Eban's style" in prompt
        assert "real engineer, Eban, will contact them as soon as possible" in prompt
        assert persona["behavior"]["focus"]
        assert not any("عبارات محببة" in item for item in persona["owner_to_complete"])
        answer = agent_brain.answer(db, "بتقدر تبني نظام RAG؟", "ar")
        assert answer and "RAG" in answer
    finally:
        db.close()
    examples = agent_brain.example_messages("ar")
    assert examples and examples[0]["role"] == "user"


def test_llm_provider_disabled_and_output_guardrails(monkeypatch):
    from app.core.config import settings
    from app.services import agent_brain
    monkeypatch.setattr(settings, "agent_llm_enabled", False)
    assert agent_brain._provider_reply([{"role": "user", "content": "hi"}]) is None
    assert agent_brain.sanitize_reply("أنا إيبان وأقبل المشروع", "ar")
    assert "can't set a price" in agent_brain.sanitize_reply("I am Eban and I accept the project", "en")
    monkeypatch.setattr(settings, "agent_forbidden_topics", "project-x")
    assert agent_brain.sanitize_reply("project-x details", "en") is None
