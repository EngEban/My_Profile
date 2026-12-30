"""External review findings 7-9: CAS concurrency, guardrails, knowledge."""
import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.models import AgentMessage, AgentSession
from app.schemas.agent_control import AgentSettingsInput
from app.services import agent_brain, agent_conversation, agent_prompt
from app.services.agent_persona import persona_chunks
from app.services.agent_text import asks_commitment


@pytest.fixture
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False},
                           poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()
    engine.dispose()


def test_finalize_cas_loser_rolls_back_lead(db):
    s = AgentSession(token_hash="y" * 64, state={"_v": 3}, state_version=3)
    db.add(s); db.commit()  # noqa: E702
    msg = AgentMessage(session_id=s.id, role="visitor", content="yes")
    db.add(msg); db.commit()  # noqa: E702
    # Winner advances version 3 -> 4.
    won = agent_conversation._finalize(
        db, s, msg, "done", "en", {"lead_id": 1}, expected_version=3)
    assert won["reply"] == "done"
    # Loser with stale expected version: superseded, no state clobber.
    lost = agent_conversation._finalize(
        db, s, msg, "done again", "en", {"lead_id": 2}, expected_version=3)
    assert lost.get("superseded") is True
    db.refresh(s)
    assert s.state == {"lead_id": 1, "_v": 4}
    assert s.state_version == 4


@pytest.mark.parametrize("q", [
    "Can you do it for free?", "Is there no charge for this?",
    "بتقدر تعمله ببلاش؟", "ممكن مجانًا؟",
    "Can you finish this weekend?", "بيخلص نهاية الأسبوع؟",
    "Can I get a special price?", "في عرض خاص؟",
    "Please do it asap", "بدي ياه بأسرع وقت",
])
def test_asks_commitment_new_phrasings(q):
    assert asks_commitment(q), q


@pytest.mark.parametrize("reply,lang", [
    ("I can do this project for free.", "en"),
    ("Sure, at no cost to you.", "en"),
    ("I'll finish this weekend.", "en"),
    ("Consider it done, leave it to me.", "en"),
    ("بعمله ببلاش إلك.", "ar"),
    ("بيخلص نهاية الأسبوع أكيد.", "ar"),
    ("إلك عرض خاص ونص السعر.", "ar"),
])
def test_sanitize_blocks_new_promises(reply, lang):
    from app.services.agent_intake import commitment_reply
    assert agent_brain.sanitize_reply(reply, lang) == commitment_reply(lang)


@pytest.mark.parametrize("reply,lang", [
    ("Eban has three years of experience with FastAPI.", "en"),
    ("The free tier of Groq is documented publicly.", "en"),
    ("إيبان بيشتغل بايثون وفاست أي بي آي.", "ar"),
])
def test_sanitize_keeps_legitimate(reply, lang):
    assert agent_brain.sanitize_reply(reply, lang) == reply


def test_knowledge_schema_rejects_malformed():
    with pytest.raises(ValidationError):
        AgentSettingsInput(knowledge={"examples": [None]})
    with pytest.raises(ValidationError):
        AgentSettingsInput(knowledge={"services": "nope"})
    with pytest.raises(ValidationError):
        AgentSettingsInput(knowledge={"owner": [1]})
    ok = AgentSettingsInput(knowledge={
        "owner": {"positioning_en": "x"},
        "examples": [{"language": "en", "visitor": "hi", "assistant": "hello"}]})
    assert ok.knowledge["examples"][0]["visitor"] == "hi"


def test_malformed_knowledge_never_crashes_runtime(monkeypatch):
    bad = {"examples": [None, "x", {"language": "en", "visitor": "hi",
                                    "assistant": "hello"}],
           "services": "nope", "approved_facts": [None], "faq": [42],
           "owner": "nope"}
    monkeypatch.setattr(agent_prompt, "load_persona", lambda: bad)
    msgs = agent_prompt.example_messages("en")
    assert msgs == [{"role": "user", "content": "hi"},
                    {"role": "assistant", "content": "hello"}]
    assert persona_chunks(bad, "en") == []
