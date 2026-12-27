"""Admin operations for profile-agent leads and conversations."""
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models import AgentLead, AgentMessage, AgentSession
from app.services.agent_common import add_message, get_admin_session, message_dict

LEAD_STATUSES = {"new", "reviewing", "waiting_client", "accepted", "rejected", "deferred"}


def lead_dict(lead: AgentLead) -> dict:
    return {k: getattr(lead, k) for k in
            ("id", "session_id", "name", "contact", "request_type", "description", "timeline",
             "summary", "priority", "fit", "seriousness", "status", "draft_reply")}


def list_leads(db: Session, status: str | None, page: int, page_size: int) -> dict:
    query = db.query(AgentLead)
    if status:
        query = query.filter(AgentLead.status == status)
    total = query.count()
    rows = (query.order_by(AgentLead.created_at.desc(), AgentLead.id.desc())
            .offset((page - 1) * page_size).limit(page_size).all())
    return {"items": [{**lead_dict(r),
                       "created_at": r.created_at.isoformat() if r.created_at else None}
                      for r in rows],
            "total": total, "page": page, "page_size": page_size}


def update_lead(db: Session, lead_id: int, status: str) -> dict:
    if status not in LEAD_STATUSES:
        raise HTTPException(status_code=422, detail="Invalid lead status")
    lead = db.get(AgentLead, lead_id)
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    lead.status = status
    db.commit()
    return lead_dict(lead)


def list_sessions(db: Session) -> dict:
    rows = db.query(AgentSession).order_by(AgentSession.updated_at.desc()).limit(100).all()
    items = []
    for row in rows:
        last = (db.query(AgentMessage).filter(AgentMessage.session_id == row.id)
                .order_by(AgentMessage.id.desc()).first())
        unread = (db.query(AgentMessage)
                  .filter(AgentMessage.session_id == row.id,
                          AgentMessage.role == "visitor",
                          AgentMessage.id > (row.owner_last_read_message_id or 0)).count())
        items.append({"id": row.id, "language": row.language, "mode": row.mode,
                      "created_at": row.created_at.isoformat() if row.created_at else None,
                      "updated_at": row.updated_at.isoformat() if row.updated_at else None,
                      "unread_count": unread,
                      "last_message": message_dict(last) if last else None})
    return {"items": items}


def session_messages(db: Session, session_id: int, after_id: int, limit: int) -> dict:
    session = get_admin_session(db, session_id)
    total = db.query(AgentMessage).filter(AgentMessage.session_id == session.id).count()
    rows = (db.query(AgentMessage).filter(AgentMessage.session_id == session.id,
                                          AgentMessage.id > after_id)
            .order_by(AgentMessage.id.asc()).limit(limit + 1).all())
    has_more = len(rows) > limit
    rows = rows[:limit]
    if rows:
        session.owner_last_read_message_id = max(
            session.owner_last_read_message_id or 0, rows[-1].id)
        db.commit()
    return {"session": {"id": session.id, "language": session.language, "mode": session.mode},
            "items": [message_dict(r) for r in rows], "total": total,
            "has_more": has_more,
            "next_after_id": rows[-1].id if rows else after_id}


def _transition(db: Session, session_id: int, mode: str, role: str,
                content_ar: str, content_en: str) -> dict:
    session = get_admin_session(db, session_id)
    if session.mode == "closed":
        raise HTTPException(status_code=409, detail="Session is closed")
    session.mode = mode
    session.owner_ack_sent = False
    msg = add_message(db, session, role,
                      content_ar if session.language == "ar" else content_en)
    db.flush()
    result = {"id": session.id, "mode": session.mode, "message_id": msg.id}
    db.commit()
    return result


def takeover(db: Session, session_id: int) -> dict:
    return _transition(db, session_id, "owner", "owner",
                       "انضم إيبان للمحادثة.", "Eban joined the conversation.")


def owner_reply(db: Session, session_id: int, content: str) -> dict:
    session = get_admin_session(db, session_id)
    if session.mode == "closed":
        raise HTTPException(status_code=409, detail="Session is closed")
    if session.mode != "owner":
        session.owner_ack_sent = False
    session.mode = "owner"
    msg = add_message(db, session, "owner", content.strip())
    db.flush()
    result = {"id": session.id, "mode": session.mode, "message_id": msg.id}
    db.commit()
    return result


def release(db: Session, session_id: int) -> dict:
    return _transition(
        db, session_id, "agent", "agent",
        "رجع المساعد الذكي يكمل معك، وإيبان بيقدر ينضم بأي وقت.",
        "The AI assistant is back with you; Eban can rejoin at any time.")


def close(db: Session, session_id: int) -> dict:
    session = get_admin_session(db, session_id)
    message_id = None
    if session.mode != "closed":
        session.mode = "closed"
        msg = add_message(
            db, session, "owner",
            "أُغلقت هاي المحادثة. شكراً لتواصلك، بتقدر تبدأ محادثة جديدة بأي وقت."
            if session.language == "ar" else
            "This conversation is closed. Thanks for reaching out; you can start a new one any time.")
        db.flush()
        message_id = msg.id
    result = {"id": session.id, "mode": session.mode, "message_id": message_id}
    db.commit()
    return result
