"""Admin operations for profile-agent leads and conversations."""
from typing import cast

from fastapi import HTTPException
from sqlalchemy import CursorResult, case, func, update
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


def list_sessions(db: Session, page: int = 1, page_size: int = 100) -> dict:
    stats = (db.query(
        AgentMessage.session_id.label("session_id"),
        func.max(AgentMessage.id).label("last_message_id"),
        func.sum(case(((AgentMessage.role == "visitor") &
                       (AgentMessage.id > func.coalesce(
                           AgentSession.owner_last_read_message_id, 0)), 1),
                      else_=0)).label("unread_count"),
    ).join(AgentSession, AgentSession.id == AgentMessage.session_id)
     .group_by(AgentMessage.session_id).subquery())
    unread_expr = func.coalesce(stats.c.unread_count, 0)
    query = (db.query(AgentSession, AgentMessage, unread_expr.label("unread_count"),
                      func.count().over().label("total"),
                      func.sum(unread_expr).over().label("total_unread"))
             .outerjoin(stats, stats.c.session_id == AgentSession.id)
             .outerjoin(AgentMessage, AgentMessage.id == stats.c.last_message_id)
             .group_by(AgentSession.id, AgentMessage.id, stats.c.last_message_id)
             .order_by(func.coalesce(stats.c.last_message_id, 0).desc(), AgentSession.id.desc()))
    rows = query.offset((page - 1) * page_size).limit(page_size).all()
    items = [{"id": row.id, "language": row.language, "mode": row.mode,
              "created_at": row.created_at.isoformat() if row.created_at else None,
              "updated_at": row.updated_at.isoformat() if row.updated_at else None,
              "unread_count": int(unread or 0),
              "last_message": message_dict(last) if last else None}
             for row, last, unread, _, _ in rows]
    return {"items": items, "total": int(rows[0][3]) if rows else 0,
            "total_unread": int(rows[0][4] or 0) if rows else 0,
            "page": page, "page_size": page_size}


def session_messages(db: Session, session_id: int, after_id: int, limit: int,
                     mark_read: bool = True) -> dict:
    session = get_admin_session(db, session_id)
    total = db.query(AgentMessage).filter(AgentMessage.session_id == session.id).count()
    rows = (db.query(AgentMessage).filter(AgentMessage.session_id == session.id,
                                          AgentMessage.id > after_id)
            .order_by(AgentMessage.id.asc()).limit(limit + 1).all())
    has_more = len(rows) > limit
    rows = rows[:limit]
    if rows and mark_read:
        session.owner_last_read_message_id = max(
            session.owner_last_read_message_id or 0, rows[-1].id)
        db.commit()
    return {"session": {"id": session.id, "language": session.language, "mode": session.mode},
            "items": [message_dict(r) for r in rows], "total": total,
            "has_more": has_more,
            "next_after_id": rows[-1].id if rows else after_id}


def _set_mode(db: Session, session: AgentSession, mode: str,
              *, reset_ack: bool | None,
              allowed_modes: tuple[str, ...]) -> bool:
    """Change mode and bump state_version atomically (CAS loop).

    The SQL predicate enforces the expected previous mode as well as
    the version, and ``allowed_modes`` never contains ``closed``:
    closed is terminal, so a transition that loaded the session while
    open, loses CAS to a concurrent close, and refreshes must fail
    instead of reopening the session. Returns False only when closing
    an already-closed session (idempotent repeat close).
    ``reset_ack=None`` resets the owner acknowledgement only when the
    previous mode differs from the target (owner_reply semantics).
    """
    for _ in range(5):
        current_mode = session.mode
        if current_mode not in allowed_modes:
            db.rollback()
            if mode == "closed" and current_mode == "closed":
                return False
            raise HTTPException(status_code=409, detail="Session is closed"
                                if current_mode == "closed" else
                                "Session mode changed concurrently; retry.")
        version = session.state_version or 0
        state = dict(session.state or {})
        do_reset = current_mode != mode if reset_ack is None else reset_ack
        values: dict = {"mode": mode, "state_version": version + 1,
                  "state": {**state, "_v": version + 1}}
        if do_reset:
            values["owner_ack_sent"] = False
        result = cast("CursorResult", db.execute(
            update(AgentSession)
            .where(AgentSession.id == session.id,
                   AgentSession.state_version == version,
                   AgentSession.mode == current_mode,
                   AgentSession.mode.in_(allowed_modes))
            .values(**values)))
        if result.rowcount == 1:
            session.mode = mode
            session.state_version = version + 1
            session.state = values["state"]
            if do_reset:
                session.owner_ack_sent = False
            return True
        db.rollback()
        db.refresh(session)
    raise HTTPException(status_code=409,
                        detail="Session changed concurrently; retry.")


def _transition(db: Session, session_id: int, mode: str, role: str,
                content_ar: str, content_en: str) -> dict:
    session = get_admin_session(db, session_id)
    if session.mode == "closed":
        raise HTTPException(status_code=409, detail="Session is closed")
    # takeover is explicitly allowed from agent or owner mode (repeat
    # takeover re-announces); release likewise, but never from closed.
    _set_mode(db, session, mode, reset_ack=True,
              allowed_modes=("agent", "owner"))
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
    _set_mode(db, session, "owner", reset_ack=None,
              allowed_modes=("agent", "owner"))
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
    if session.mode != "closed" and _set_mode(
            db, session, "closed", reset_ack=False,
            allowed_modes=("agent", "owner")):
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
