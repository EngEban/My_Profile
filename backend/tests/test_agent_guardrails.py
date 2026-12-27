import pytest

from app.core.config import settings
from app.services import agent as svc
from app.services import agent_brain


@pytest.fixture(autouse=True)
def fake_forbidden(monkeypatch):
    monkeypatch.setattr(settings, "agent_forbidden_topics", "project-x,مشروع-سري", raising=False)


def test_forbidden_topics_from_env_setting():
    assert svc.is_forbidden("Tell me about Project-X")
    assert svc.is_forbidden("احكي عن مشروع-سري")
    assert not svc.is_forbidden("Tell me about published projects")


@pytest.mark.parametrize("reply", [
    "It will cost $500 and be ready in two weeks.",
    "السعر 500 دولار وبخلص خلال أسبوع",
    "Sure, Eban accepts your project.",
    "التكلفة ٥٠٠ دولار مع خصم ٢٠٪",
    "We guarantee delivery by 2027-01-15.",
    "إيبان يقبل المشروع وبيسلّم خلال ٣ أيام",
    "That is 500 USD with a 20% discount.",
])
def test_sanitize_blocks_commitments(reply):
    lang = "ar" if any("\u0600" <= c <= "\u06ff" for c in reply) else "en"
    result = agent_brain.sanitize_reply(reply, lang)
    assert result == svc.commitment_reply(lang)


@pytest.mark.parametrize("reply", [
    "Eban built a RAG system over 73,633 items with retrieval under 500ms.",
    "بنى إيبان نظام RAG على 73,633 عنصراً واسترجاعاً أقل من 500ms.",
    "The published project took two weeks to build.",
])
def test_sanitize_allows_legitimate(reply):
    lang = "ar" if any("\u0600" <= c <= "\u06ff" for c in reply) else "en"
    assert agent_brain.sanitize_reply(reply, lang) == reply


def test_sanitize_allows_quoted_published_timeline():
    approved = "The published case study says delivery in two weeks for that past project."
    assert agent_brain.sanitize_reply(approved, "en", approved_texts=[approved]) == approved


def test_history_order_excludes_current_and_keeps_oldest(monkeypatch):
    from fastapi.testclient import TestClient

    import app.api.agent as agent_api
    from app.main import app
    captured = []
    monkeypatch.setattr(agent_api, "enqueue_owner", lambda db, s, b: True)
    monkeypatch.setattr(agent_api.agent_brain, "prepare_answer",
                        lambda db, text, lang, history=None: captured.append(list(history or [])) or
                        {"chunks": [], "messages": [], "fallback": "ok", "llm_available": False})
    with TestClient(app) as client:
        data = client.post("/api/v1/public/agent/session", json={"language": "en"}).json()
        token = data["session_token"]
        for text in ("first question", "second question", "third question"):
            client.post("/api/v1/public/agent/message",
                        json={"session_token": token, "content": text})
    contents = [m["content"] for m in captured[-1]]
    assert "first question" in contents
    assert "second question" in contents
    assert "third question" not in contents
    assert contents.index("first question") < contents.index("second question")
