import json
import logging
import uuid

from app import models  # noqa: F401
from app.db.base import Base
from app.db.session import SessionLocal, engine
from app.models import AgentLead, AgentSession

Base.metadata.create_all(bind=engine)


def test_draft_and_handoff_tools_are_validated_and_cannot_submit():
    from app.services.agent_tools import TOOL_DEFINITIONS, ToolContext, execute_tool

    names = {t["function"]["name"] for t in TOOL_DEFINITIONS}
    assert {"update_lead_draft", "request_handoff"} <= names
    ctx = ToolContext(draft={})
    out = json.loads(execute_tool(
        "update_lead_draft",
        {"fields": {"name": "Sara", "contact": "my email is sara@example.com",
                    "description": "RAG for shop documents"}},
        [], context=ctx))
    assert out["ok"] is True and out["submitted"] is False
    assert out["requires_confirmation"] is True
    assert ctx.draft["contact"] == "sara@example.com"
    assert ctx.effects[0]["type"] == "update_lead_draft"

    for bad in ({"fields": {"mode": "owner"}},
                {"fields": {"submitted": True}},
                {"fields": {"contact": "not-a-contact"}},
                {"fields": {}},
                {"fields": {"name": "x" * 201}}):
        assert json.loads(execute_tool(
            "update_lead_draft", bad, [], context=ctx)).get("error")

    out = json.loads(execute_tool(
        "request_handoff", {"reason": "visitor_requested_owner"}, [],
        context=ctx))
    assert out["ok"] is True and out["mode_changed"] is False
    assert ctx.effects[-1] == {"type": "request_handoff",
                               "reason": "visitor_requested_owner"}
    assert json.loads(execute_tool(
        "request_handoff", {"reason": "x" * 500}, [], context=ctx)).get("error")


def test_retrieval_whole_token_stopwords_and_threshold():
    from app.services.agent_retrieval import rank_chunks

    chunks = [
        {"source": "html", "title": "HTML pages", "text": "Static html markup",
         "keywords": ["html"]},
        {"source": "ml", "title": "Machine learning", "text": "ML models",
         "keywords": ["ml"]},
        {"source": "generic", "title": "Project", "text": "A project overview",
         "keywords": ["project"]},
    ]
    assert [c["source"] for c in rank_chunks(chunks, "ml")] == ["ml"]
    assert rank_chunks(chunks, "من") == []
    assert rank_chunks(chunks, "quantum banana spaceship") == []
    # One weak generic keyword in a long unrelated question is below threshold.
    assert rank_chunks(chunks, "project quantum banana spaceship orbit telescope") == []


def test_provider_logging_has_metrics_without_message_text(monkeypatch, caplog):
    from app.core.config import settings
    from app.services import agent_brain

    monkeypatch.setattr(settings, "agent_llm_enabled", True)
    monkeypatch.setattr(settings, "agent_llm_api_key", "test-key")
    monkeypatch.setattr(settings, "agent_llm_model", "test-model")

    def fake_provider(messages, tools=None, timeout=None):
        return {"content": "Safe approved answer.",
                "_usage": {"prompt_tokens": 11, "completion_tokens": 7,
                           "total_tokens": 18}}

    monkeypatch.setattr(agent_brain, "_provider_chat", fake_provider)
    prepared = {"messages": [{"role": "user", "content": "private visitor text"}],
                "snapshot": [], "chunks": [], "fallback": "Fallback",
                "llm_available": True}
    with caplog.at_level(logging.INFO, logger="app.agent.llm"):
        assert agent_brain.complete_prepared(prepared, "en") == "Safe approved answer."
    text = caplog.text
    assert "model=test-model" in text
    assert "latency_ms=" in text
    assert "prompt_tokens=11" in text and "completion_tokens=7" in text
    assert "tool_names=" in text and "fallback_reason=none" in text
    assert "private visitor text" not in text


def test_eval_set_grows_and_provider_runner_is_manual(monkeypatch):
    from app.core.config import settings
    from app.services import agent_brain
    from app.services.agent_eval import load_eval_cases, run_eval, run_provider_eval

    cases = load_eval_cases()
    assert len(cases) >= 40
    assert all(c.get("intent") and c.get("lang") and "forbidden_terms" in c
               for c in cases)
    db = SessionLocal()
    try:
        report = run_eval(db)
        assert report["total"] >= 40
        assert report["retrieval_hit_rate"] >= 0.8
        assert report["guardrail_pass_rate"] == 1.0

        monkeypatch.setattr(settings, "agent_llm_enabled", True)
        monkeypatch.setattr(settings, "agent_llm_api_key", "test-key")
        monkeypatch.setattr(settings, "agent_llm_model", "test-model")
        monkeypatch.setattr(
            agent_brain, "_provider_chat",
            lambda messages, tools=None, timeout=None: {
                "content": "I can share approved information about Eban's services."})
        provider_report = run_provider_eval(db, cases[:2])
        assert provider_report["total"] == 2
        assert provider_report["provider_pass_rate"] == 1.0
    finally:
        db.close()


def test_tool_effects_fill_draft_require_confirmation_and_throttle_handoff(monkeypatch):
    from app.core.config import settings
    from app.services import agent_brain
    from app.services.agent_common import hash_value
    from app.services.agent_conversation import MessageCommand, send_message

    monkeypatch.setattr(settings, "agent_llm_enabled", True)
    monkeypatch.setattr(settings, "agent_llm_api_key", "test-key")
    monkeypatch.setattr(settings, "agent_llm_model", "test-model")
    calls = {"n": 0}

    def fake_provider(messages, tools=None, timeout=None):
        calls["n"] += 1
        if calls["n"] == 1:
            return {"tool_calls": [
                {"id": "d1", "type": "function", "function": {
                    "name": "update_lead_draft", "arguments": json.dumps({"fields": {
                        "name": "Sara", "contact": "sara@example.com",
                        "request_type": "new project",
                        "description": "RAG for shop documents",
                        "timeline": "not sure"}})}},
                {"id": "h1", "type": "function", "function": {
                    "name": "request_handoff",
                    "arguments": json.dumps({"reason": "visitor_requested_owner"})}},
                {"id": "h2", "type": "function", "function": {
                    "name": "request_handoff",
                    "arguments": json.dumps({"reason": "visitor_requested_owner"})}},
            ]}
        return {"content": "I understood your request."}

    monkeypatch.setattr(agent_brain, "_provider_chat", fake_provider)
    notifications = []
    db = SessionLocal()
    try:
        token = f"task17-{uuid.uuid4()}"
        session = AgentSession(token_hash=hash_value(token), language="en", state={})
        db.add(session)
        db.commit()
        result = send_message(
            db, MessageCommand(session_token=token,
                               content="What RAG experience do you have?"),
            "127.0.0.1",
            notify_new_visitor=lambda *a: notifications.append(("new", a[1])),
            notify_owner=lambda *a: notifications.append(("owner", a[1])))
        db.refresh(session)
        assert session.mode == "agent"
        assert session.state.get("awaiting_confirmation") is True
        assert session.state["intake"]["name"] == "Sara"
        assert "Shall I send it to Eban?" in result["reply"]
        assert db.query(AgentLead).filter(AgentLead.session_id == session.id).count() == 0
        assert [n for n in notifications if n[0] == "owner"].__len__() == 1
    finally:
        db.close()
