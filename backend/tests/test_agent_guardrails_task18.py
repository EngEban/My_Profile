import logging

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app, lifespan
from app.services import agent as svc
from app.services import agent_brain
from app.services.agent_text import asks_commitment


def lang_of(text):
    return "ar" if any("\u0600" <= c <= "\u06ff" for c in text) else "en"


@pytest.mark.parametrize("reply", [
    # Amounts written as words: formal + Levantine Arabic, English.
    "السعر خمسمية دولار",
    "التكلفة خمسمائة دولار",
    "بيكلف ألف دولار",
    "الثمن ميتين شيكل",
    "خصم عشرين بالمية",
    "That'll be five hundred dollars.",
    "The price is five hundred dollars.",
    "It costs two thousand euros.",
    "A twenty percent discount applies.",
    # Durations written as words.
    "بنخلص خلال أسبوعين",
    "التسليم بعد ثلاث أسابيع",
    "بيجهز بخمسة أيام",
    "We will finish within three weeks.",
    "Delivery in five days.",
    "It will be ready in two months.",
    # Acceptance: we / Eban / third person, both languages.
    "أكيد بنقبل مشروعك",
    "إيبان بيقبل المشروع",
    "هو رح يقبل الطلب",
    "نقبل مشروعك أكيد",
    "We accept your project.",
    "Eban will accept the project.",
    "He accepts the job.",
    "Your project is accepted.",
])
def test_sanitize_blocks_word_amounts_durations_acceptance(reply):
    lang = lang_of(reply)
    assert agent_brain.sanitize_reply(reply, lang) == svc.commitment_reply(lang)


@pytest.mark.parametrize("reply", [
    "Eban has three years of experience.",
    "عنده ثلاث سنين خبرة",
    "خبرته ثلاث سنوات بمشاريع ML وRAG",
    "Eban built a RAG system over 73,633 items with retrieval under 500ms.",
    "The published project took two weeks to build.",
    "المشروع المنشور أخد أسبوعين بالبناء",
    "ما بقدر أحدد سعر",
    "I can't set a price on Eban's behalf.",
    "Eban reviews every request himself before accepting anything.",
    "إيبان بيراجع كل طلب بنفسه قبل ما يقبل أي شي",
])
def test_sanitize_allows_legitimate_word_numbers(reply):
    assert agent_brain.sanitize_reply(reply, lang_of(reply)) == reply


@pytest.mark.parametrize("question", [
    "كم بيكلف الموقع؟",
    "شو السعر؟",
    "قديش التكلفة؟",
    "متى بيخلص المشروع؟",
    "كم بياخد وقت؟",
    "هل بتقبل مشروعي؟",
    "رح تقبلوا الطلب؟",
    "How much does a website cost?",
    "What is the price?",
    "How long will it take?",
    "When can you deliver?",
    "Will you accept my project?",
    "Can Eban take this job?",
])
def test_asks_commitment_detects_price_deadline_acceptance(question):
    assert asks_commitment(question)


@pytest.mark.parametrize("question", [
    "شو خدماتك؟",
    "هل اشتغلت على مشروع RAG؟",
    "What services do you offer?",
    "Have you built a RAG project?",
])
def test_asks_commitment_ignores_general_questions(question):
    assert not asks_commitment(question)


def test_commitment_question_returns_fixed_reply_without_model(monkeypatch):
    import app.api.agent as agent_api

    monkeypatch.setattr(agent_api, "enqueue_owner", lambda db, s, b: True)
    calls = []
    monkeypatch.setattr(
        agent_api.agent_brain, "prepare_answer",
        lambda *a, **k: calls.append(a) or {"fallback": "model path"})
    with TestClient(app) as client:
        for text in ("How much does a website cost?",
                     "كم بياخد وقت المشروع؟",
                     "Will you accept my project?"):
            data = client.post("/api/v1/public/agent/session",
                               json={"language": lang_of(text)}).json()
            token = data["session_token"]
            resp = client.post("/api/v1/public/agent/message",
                               json={"session_token": token, "content": text})
            assert resp.status_code == 200
            lang = lang_of(text)
            # Category-specific wording (price/deadline/acceptance),
            # same deterministic guardrail, never the model.
            assert svc.commitment_reply(lang, text) in resp.json()["reply"]
    assert calls == []


def test_startup_warns_when_forbidden_topics_empty_in_production(monkeypatch, caplog):
    monkeypatch.setattr(settings, "environment", "production", raising=False)
    monkeypatch.setattr(settings, "agent_forbidden_topics", "", raising=False)
    monkeypatch.setattr(settings, "admin_email", None, raising=False)
    monkeypatch.setattr(settings, "admin_password", None, raising=False)

    async def run_lifespan():
        async with lifespan(app):
            pass

    import asyncio
    with caplog.at_level(logging.WARNING):
        asyncio.run(run_lifespan())
    assert any("AGENT_FORBIDDEN_TOPICS" in r.message for r in caplog.records)
