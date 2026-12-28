"""The persona must never promise blanket acceptance.

Eban welcomes requests of many kinds from any client, but acceptance is
his decision alone after reviewing scope. Visitor-facing persona text
(approved facts, FAQ answers, example assistant replies, services, owner
positioning, signature phrases) must not claim that all services, clients
or projects are accepted, in Arabic or English.
"""
import json
import re
from pathlib import Path

import pytest

PERSONA_PATH = Path(__file__).resolve().parents[1] / "agent_knowledge" / "persona.json"

_EN_NOUNS = r"(?:services?|clients?|projects?|requests?|jobs?)"
_AR_NOUNS = (r"(?:الخدمات|خدمات|العملاء|عملاء|المشاريع|مشاريع|الطلبات|طلبات|"
             r"الأعمال|اعمال|خدمة|عميل|مشروع|طلب|شغل)")
_AR_VERBS = (r"(?:يقبل|بيقبل|تقبل|بتقبل|بنقبل|نقبل|أقبل|اقبل|"
             r"يقبلوا|بيقبلوا|تقبلوا|بتقبلوا|قبول)")

BLANKET_ACCEPTANCE_PATTERNS = tuple(re.compile(pattern, re.IGNORECASE) for pattern in (
    # English: "accepts/takes (on) all/any/every services/clients/projects..."
    r"\b(?:accept|accepts|accepted|accepting|take|takes|taking)\b"
    r"(?:\s+on)?(?:\s+\w+){0,3}?\s+(?:all|any|every)\s+" + _EN_NOUNS + r"\b",
    # English passive: "all clients are accepted", "every project accepted".
    r"\b(?:all|any|every)\s+" + _EN_NOUNS + r"\s+(?:(?:is|are|will\s+be)\s+)?accepted\b",
    # English noun form: "acceptance of all projects".
    r"\bacceptance\s+of\s+(?:all|any|every)\s+" + _EN_NOUNS + r"\b",
    # Arabic: "يقبل/بيقبل جميع/كل/أي الخدمات/العملاء/المشاريع/..."
    _AR_VERBS + r"(?:\s+\S+){0,2}?\s+(?:و\s*)?(?:جميع|كل|أي|اي|كافة)\s+" + _AR_NOUNS + r"\b",
    # Arabic passive: "جميع المشاريع مقبولة", "أي مشروع مقبول".
    r"(?:جميع|كل|أي|اي|كافة)\s+" + _AR_NOUNS + r"\s+مقبول\w*",
))


def blanket_acceptance_claim(text: str) -> str | None:
    """Return the offending phrase if text promises blanket acceptance."""
    for pattern in BLANKET_ACCEPTANCE_PATTERNS:
        match = pattern.search(text or "")
        if match:
            return match.group(0)
    return None


def _visitor_facing_texts(persona: dict):
    """Yield (location, text) for every persona field a visitor can see
    or the assistant can say. Visitor questions and internal voice/behavior
    instructions are not claims, so they are not scanned."""
    owner = persona.get("owner") or {}
    for key, value in owner.items():
        if key.endswith(("_ar", "_en")) and isinstance(value, str):
            yield f"owner.{key}", value
    for fact in persona.get("approved_facts") or []:
        for lang in ("ar", "en"):
            if fact.get(lang):
                yield f"approved_facts[{fact.get('id')}].{lang}", str(fact[lang])
    for faq in persona.get("faq") or []:
        for lang in ("ar", "en"):
            if faq.get(f"answer_{lang}"):
                yield f"faq[{faq.get('id')}].answer_{lang}", str(faq[f"answer_{lang}"])
    for index, example in enumerate(persona.get("examples") or []):
        if example.get("assistant"):
            yield f"examples[{index}].assistant", str(example["assistant"])
    for service in persona.get("services") or []:
        for field in ("title_ar", "title_en", "description_ar", "description_en"):
            if service.get(field):
                yield f"services[{service.get('id')}].{field}", str(service[field])
    voice = persona.get("voice") or {}
    for field in ("signature_phrases_ar", "signature_phrases_en"):
        for phrase in voice.get(field) or []:
            yield f"voice.{field}", str(phrase)


def test_persona_has_no_blanket_acceptance_claim():
    persona = json.loads(PERSONA_PATH.read_text(encoding="utf-8"))
    offenders = [
        f"{location}: {claim!r} in {text!r}"
        for location, text in _visitor_facing_texts(persona)
        if (claim := blanket_acceptance_claim(text))
    ]
    assert not offenders, (
        "Visitor-facing persona text must welcome requests without promising "
        "acceptance; Eban decides after reviewing scope. Offenders:\n"
        + "\n".join(offenders))


@pytest.mark.parametrize("text", [
    "Eban accepts all services and all clients.",
    "Eban takes any project.",
    "We take on every job.",
    "All clients are accepted.",
    "إيبان يقبل جميع الخدمات وجميع العملاء.",
    "إيبان بيقبل جميع الخدمات والعملاء.",
    "إيبان بيقبل أي مشروع.",
    "جميع المشاريع مقبولة.",
])
def test_blanket_acceptance_claims_are_detected(text):
    assert blanket_acceptance_claim(text)


@pytest.mark.parametrize("text", [
    ("Eban welcomes requests of many kinds. Tell me what you want to build "
     "and I'll prepare a summary; he reviews the scope and decides himself."),
    "Eban reviews every request himself before accepting anything.",
    ("إيبان بيرحب بطلبات من مختلف الأنواع. احكيلي شو بدك تبني وبجهز ملخص، "
     "وهو بيراجع النطاق وبيقرر بنفسه."),
    "إيبان بيراجع كل طلب بنفسه قبل ما يقبل أي شي.",
    "إيبان يجتمع في أي مكان مريح يقبله العميل: شات موقعه أو واتساب.",
])
def test_welcome_and_review_wording_is_not_a_blanket_claim(text):
    assert blanket_acceptance_claim(text) is None


@pytest.mark.parametrize("question,lang,expected", [
    ("بتقبلوا أي مشروع؟", "ar", "بيراجع النطاق وبيقرر بنفسه"),
    ("do you take all clients?", "en", "reviews the scope and decides himself"),
])
def test_acceptance_questions_promise_nothing_with_llm_disabled(
        monkeypatch, question, lang, expected):
    from app import models  # noqa: F401
    from app.core.config import settings
    from app.db.base import Base
    from app.db.session import SessionLocal, engine
    from app.services import agent_brain

    monkeypatch.setattr(settings, "agent_llm_enabled", False)
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        reply = agent_brain.answer(db, question, lang)
    finally:
        db.close()
    assert reply
    assert blanket_acceptance_claim(reply) is None
    assert expected in reply
