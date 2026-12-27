import json

from app import models  # noqa: F401
from app.db.base import Base
from app.db.session import SessionLocal, engine
from app.models import Project

Base.metadata.create_all(bind=engine)


def _seed():
    db = SessionLocal()
    try:
        if not db.query(Project).filter(Project.slug == "rag-demo").first():
            db.add(Project(slug="rag-demo", title="Arabic RAG System", title_ar="نظام RAG عربي",
                           excerpt="Retrieval over Arabic documents", status="published",
                           technologies=["Python", "FastAPI", "RAG"]))
        db.commit()
    finally:
        db.close()


def test_retrieval_scores_dedupes_and_ranks_exact_phrase():
    from app.services.agent_retrieval import rank_chunks
    chunks = [
        {"source": "a", "title": "Generic Python", "text": "Python APIs", "keywords": ["python"]},
        {"source": "b", "title": "Arabic RAG", "text": "Arabic RAG retrieval", "keywords": ["rag"]},
        {"source": "b", "title": "Arabic RAG", "text": "Arabic RAG retrieval", "keywords": ["rag"]},
    ]
    ranked = rank_chunks(chunks, "Arabic RAG retrieval", limit=5)
    assert [c["source"] for c in ranked] == ["b", "a"] or [c["source"] for c in ranked] == ["b"]
    assert ranked[0]["score"] > 0


def test_read_only_tools_validate_and_execute_on_snapshot():
    from app.services.agent_tools import TOOL_DEFINITIONS, execute_tool
    names = {t["function"]["name"] for t in TOOL_DEFINITIONS}
    assert names == {"search_knowledge", "list_projects", "list_skills",
                     "update_lead_draft", "request_handoff"}
    snapshot = [
        {"source": "cms:project:rag-demo", "title": "Arabic RAG", "text": "Docs", "keywords": ["rag"]},
        {"source": "cms:skill:1", "title": "FastAPI", "text": "Backend", "keywords": ["fastapi"]},
    ]
    out = json.loads(execute_tool("search_knowledge", {"query": "RAG", "limit": 99}, snapshot))
    assert out["results"][0]["source"] == "cms:project:rag-demo"
    assert json.loads(execute_tool("delete_everything", {}, snapshot))["error"]
    assert json.loads(execute_tool("search_knowledge", {"query": ""}, snapshot))["error"]


def test_provider_tool_call_loop_is_bounded_and_grounded(monkeypatch):
    from app.core.config import settings
    from app.services import agent_brain
    _seed()
    monkeypatch.setattr(settings, "agent_llm_enabled", True)
    monkeypatch.setattr(settings, "agent_llm_api_key", "test-key")
    monkeypatch.setattr(settings, "agent_llm_model", "test-model")
    calls = []

    def fake_provider(messages, tools=None):
        calls.append((messages, tools))
        if len(calls) == 1:
            return {"tool_calls": [{"id": "c1", "type": "function", "function": {
                "name": "search_knowledge", "arguments": json.dumps({"query": "RAG"})}}]}
        assert any(m.get("role") == "tool" and "rag-demo" in m.get("content", "") for m in messages)
        return {"content": "وجدت مشروع Arabic RAG System المنشور."}

    monkeypatch.setattr(agent_brain, "_provider_chat", fake_provider)
    db = SessionLocal()
    try:
        prepared = agent_brain.prepare_answer(db, "شو مشاريع RAG؟", "ar")
    finally:
        db.close()
    reply = agent_brain.complete_prepared(prepared, "ar")
    assert "Arabic RAG" in reply
    assert len(calls) == 2
    assert calls[0][1]  # tools offered


def test_eval_dataset_and_runner_report_metrics():
    from app.services.agent_eval import load_eval_cases, run_eval
    _seed()
    cases = load_eval_cases()
    assert len(cases) >= 40
    db = SessionLocal()
    try:
        report = run_eval(db)
    finally:
        db.close()
    assert report["total"] == len(cases)
    assert report["retrieval_hit_rate"] >= 0.8
    assert report["guardrail_pass_rate"] == 1.0
