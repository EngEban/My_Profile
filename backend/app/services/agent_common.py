"""Shared persistence helpers for public and admin agent operations."""
import hashlib
import hmac

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import AgentMessage, AgentSession
from app.services.content import rate_limit_exceeded, record_rate_limit_hit
from app.services.notifications import enqueue_notification


def hash_value(value: str) -> str:
    return hmac.new(settings.secret_key.encode(), value.encode(), hashlib.sha256).hexdigest()


def get_session(db: Session, token: str, *, allow_closed: bool = False) -> AgentSession:
    row = db.query(AgentSession).filter(AgentSession.token_hash == hash_value(token)).first()
    if not row or (row.mode == "closed" and not allow_closed):
        raise HTTPException(status_code=404, detail="Session not found")
    return row


def message_dict(row: AgentMessage) -> dict:
    return {"id": row.id, "role": row.role, "content": row.content, "channel": row.channel,
            "created_at": row.created_at.isoformat() if row.created_at else None}


def get_admin_session(db: Session, session_id: int) -> AgentSession:
    session = db.get(AgentSession, session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    return session


def add_message(db, session, role, content, channel="text", client_message_id=None):
    msg = AgentMessage(session_id=session.id, role=role, content=content, channel=channel,
                       client_message_id=client_message_id)
    db.add(msg)
    return msg


def enqueue_new_visitor(db, subject, body):
    """Queue a new-visitor email subject to a global throttle."""
    key = hash_value("agent-new-visitor-email")
    if rate_limit_exceeded(db, "agent_new_visitor_email", key,
                           limit=settings.agent_new_visitor_email_limit,
                           window_seconds=settings.agent_new_visitor_email_window_seconds):
        return None
    record_rate_limit_hit(db, "agent_new_visitor_email", key,
                          window_seconds=settings.agent_new_visitor_email_window_seconds,
                          commit=False)
    return enqueue_notification(db, "new_visitor", subject, body)
