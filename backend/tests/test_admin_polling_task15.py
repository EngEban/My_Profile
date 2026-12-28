from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.models import AgentMessage, AgentSession
from app.services import agent_admin

ROOT = Path(__file__).resolve().parents[2]


def _db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return engine, sessionmaker(bind=engine)()


def _session(db, token):
    row = AgentSession(token_hash=token, language="en", mode="agent")
    db.add(row)
    db.flush()
    return row


def test_sessions_ordered_by_latest_message_paginated_and_one_query():
    engine, db = _db()
    first, second = _session(db, "a" * 64), _session(db, "b" * 64)
    db.add_all([
        AgentMessage(session_id=first.id, role="visitor", content="old"),
        AgentMessage(session_id=second.id, role="visitor", content="newer"),
        AgentMessage(session_id=first.id, role="visitor", content="newest"),
    ])
    db.commit()
    statements = []
    event.listen(engine, "before_cursor_execute", lambda *args: statements.append(args[2]))
    result = agent_admin.list_sessions(db, page=1, page_size=1)
    assert [item["id"] for item in result["items"]] == [first.id]
    assert result["total"] == 2 and result["total_unread"] == 3
    assert result["page"] == 1 and result["page_size"] == 1
    assert len([s for s in statements if s.lstrip().upper().startswith("SELECT")]) <= 2
    assert agent_admin.list_sessions(db, page=2, page_size=1)["items"][0]["id"] == second.id


def test_transcript_can_poll_without_marking_read():
    _, db = _db()
    session = _session(db, "c" * 64)
    msg = AgentMessage(session_id=session.id, role="visitor", content="hello")
    db.add(msg)
    db.commit()
    page = agent_admin.session_messages(db, session.id, 0, 1, mark_read=False)
    assert page["items"][0]["content"] == "hello"
    assert not db.get(AgentSession, session.id).owner_last_read_message_id
    agent_admin.session_messages(db, session.id, 0, 1, mark_read=True)
    assert db.get(AgentSession, session.id).owner_last_read_message_id == msg.id


def test_frontend_polling_badge_null_session_and_cursor_guards():
    page = (ROOT / "frontend/src/pages/AgentPage.tsx").read_text()
    layout = (ROOT / "frontend/src/layouts/AdminLayout.tsx").read_text()
    chat = (ROOT / "frontend/src/components/AgentChat.tsx").read_text()
    assert "refetchInterval" in page and "8000" in page and "4000" in page
    assert "document.visibilityState" in page
    assert "has_more" in page and "next_after_id" in page
    assert "lead.session_id !== null" in page
    assert "total_unread" in layout and "unread" in layout
    # Sending must not jump cursor past an owner message inserted before reply.
    assert "data.visitor_message_id || 0, data.reply_message_id" not in chat
    assert "modeRef.current === 'owner' ? 1 : 7" in chat
