import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_admin
from app.core.config import settings
from app.db.session import get_db
from app.models import AgentLead, AgentLlmUsage, AgentMessage, AgentSession
from app.services import agent as svc
from app.services import agent_brain
from app.services.content import rate_limit_exceeded, record_rate_limit_hit
from app.services.notifications import enqueue_notification, enqueue_owner

public_router = APIRouter(prefix="/public/agent", tags=["Profile Agent"])
admin_router = APIRouter(prefix="/admin/agent", tags=["Profile Agent Admin"],
                         dependencies=[Depends(get_current_admin)])


class SessionInput(BaseModel):
    language: str = Field(default="ar", max_length=5)


class MessageInput(BaseModel):
    session_token: str = Field(min_length=16, max_length=128)
    content: str = Field(min_length=1, max_length=2000)
    channel: str = Field(default="text", max_length=10)
    client_message_id: str | None = Field(default=None, min_length=1, max_length=128,
                                           pattern=r"^[A-Za-z0-9._:-]+$")


class LeadStatusInput(BaseModel):
    status: str = Field(max_length=30)


class OwnerReplyInput(BaseModel):
    content: str = Field(min_length=1, max_length=2000)


def _hash(value: str) -> str:
    return hmac.new(settings.secret_key.encode(), value.encode(), hashlib.sha256).hexdigest()


def _session(db: Session, token: str, *, allow_closed: bool = False) -> AgentSession:
    row = db.query(AgentSession).filter(AgentSession.token_hash == _hash(token)).first()
    if not row or (row.mode == "closed" and not allow_closed):
        raise HTTPException(status_code=404, detail="Session not found")
    return row


def _message_dict(row: AgentMessage) -> dict:
    return {"id": row.id, "role": row.role, "content": row.content, "channel": row.channel,
            "created_at": row.created_at.isoformat() if row.created_at else None}


def _admin_session(db: Session, session_id: int) -> AgentSession:
    session = db.get(AgentSession, session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    return session


def _add(db, session, role, content, channel="text", client_message_id=None):
    msg = AgentMessage(session_id=session.id, role=role, content=content, channel=channel,
                       client_message_id=client_message_id)
    db.add(msg)
    return msg


def _enqueue_new_visitor(db, subject, body):
    """Queue a new-visitor email subject to a global throttle."""
    key = _hash("agent-new-visitor-email")
    if rate_limit_exceeded(db, "agent_new_visitor_email", key,
                           limit=settings.agent_new_visitor_email_limit,
                           window_seconds=settings.agent_new_visitor_email_window_seconds):
        return None
    record_rate_limit_hit(db, "agent_new_visitor_email", key,
                          window_seconds=settings.agent_new_visitor_email_window_seconds,
                          commit=False)
    return enqueue_notification(db, "new_visitor", subject, body)


def _reserve_llm_call(db: Session) -> bool:
    """Atomically reserve one provider call against today's cap."""
    if not (settings.agent_llm_enabled and settings.agent_llm_api_key
            and settings.agent_llm_model):
        return False
    day = datetime.now(timezone.utc).date().isoformat()
    if db.get(AgentLlmUsage, day) is None:
        try:
            db.add(AgentLlmUsage(day=day, calls=0))
            db.commit()
        except IntegrityError:
            db.rollback()
    result = db.execute(
        update(AgentLlmUsage)
        .where(AgentLlmUsage.day == day,
               AgentLlmUsage.calls < settings.agent_llm_daily_call_cap)
        .values(calls=AgentLlmUsage.calls + 1)
    )
    db.commit()
    return result.rowcount == 1


@public_router.post("/session")
def start_session(payload: SessionInput, request: Request, db: Session = Depends(get_db)):
    if not settings.agent_enabled:
        raise HTTPException(status_code=503, detail="Agent is disabled")
    ip = request.client.host if request.client else "unknown"
    ip_hash = _hash(ip)
    if rate_limit_exceeded(db, "agent_session", ip_hash, limit=20, window_seconds=3600):
        raise HTTPException(status_code=429, detail="Too many sessions. Please try again later.")
    record_rate_limit_hit(db, "agent_session", ip_hash, window_seconds=3600)
    token = secrets.token_urlsafe(32)
    lang = "ar" if payload.language.startswith("ar") else "en"
    session = AgentSession(token_hash=_hash(token), language=lang, state={}, ip_hash=ip_hash)
    db.add(session)
    db.flush()
    greeting = svc.DISCLAIMER[lang]
    greeting_msg = _add(db, session, "agent", greeting)
    db.flush()
    greeting_id = greeting_msg.id
    db.commit()
    return {"session_token": token, "language": lang, "greeting": greeting,
            "llm_enabled": settings.agent_llm_enabled,
            "greeting_message_id": greeting_id,
            "suggestions": (["شو خدماتك؟", "اعرض مشاريع الذكاء الاصطناعي", "بدي أطلب مشروع"]
                            if lang == "ar" else
                            ["What are your services?", "Show AI projects", "I want to request a project"])}


@public_router.post("/message")
def send_message(payload: MessageInput, request: Request, db: Session = Depends(get_db)):
    if not settings.agent_enabled:
        raise HTTPException(status_code=503, detail="Agent is disabled")
    session = _session(db, payload.session_token)
    if payload.client_message_id:
        existing = (db.query(AgentMessage)
                    .filter(AgentMessage.session_id == session.id,
                            AgentMessage.client_message_id == payload.client_message_id)
                    .first())
        if existing is not None:
            if existing.response_payload and existing.response_payload.get("status") != "processing":
                return {**existing.response_payload, "duplicate": True}
            raise HTTPException(status_code=409,
                                detail="Message is still being processed; retry shortly.")
    count = db.query(AgentMessage).filter(AgentMessage.session_id == session.id,
                                          AgentMessage.role == "visitor").count()
    if count >= settings.agent_max_messages_per_session:
        raise HTTPException(status_code=429, detail="Session message limit reached. Please use the contact form.")
    ip = request.client.host if request.client else "unknown"
    ip_key = _hash(ip)
    session_key = _hash(f"agent-session:{session.id}")
    if (rate_limit_exceeded(db, "agent_message_ip", ip_key,
                            limit=settings.agent_message_ip_limit,
                            window_seconds=settings.agent_message_ip_window_seconds)
            or rate_limit_exceeded(db, "agent_message_session", session_key,
                                   limit=settings.agent_message_session_limit,
                                   window_seconds=settings.agent_message_session_window_seconds)):
        raise HTTPException(status_code=429, detail="Too many messages. Please try again later.")
    record_rate_limit_hit(db, "agent_message_ip", ip_key,
                          window_seconds=settings.agent_message_ip_window_seconds, commit=False)
    record_rate_limit_hit(db, "agent_message_session", session_key,
                          window_seconds=settings.agent_message_session_window_seconds, commit=False)
    text = payload.content.strip()
    prior_state = dict(session.state or {})
    if prior_state.get("intake_field") or prior_state.get("awaiting_confirmation"):
        # Keep the session language during intake: emails, phone numbers,
        # URLs and names must never switch an Arabic chat to English.
        lang = session.language
    else:
        lang = svc.detect_language(text, session.language)
        session.language = lang
    session_id = session.id
    visitor_msg = _add(db, session, "visitor", text,
                       "voice" if payload.channel == "voice" else "text",
                       client_message_id=payload.client_message_id)
    if payload.client_message_id:
        visitor_msg.response_payload = {"status": "processing"}
    try:
        db.flush()
    except IntegrityError:
        # Concurrent retry with the same client_message_id won the insert.
        db.rollback()
        existing = (db.query(AgentMessage)
                    .filter(AgentMessage.session_id == session_id,
                            AgentMessage.client_message_id == payload.client_message_id)
                    .first())
        if existing is not None and existing.response_payload \
                and existing.response_payload.get("status") != "processing":
            return {**existing.response_payload, "duplicate": True}
        raise HTTPException(status_code=409,
                            detail="Message is still being processed; retry shortly.")
    visitor_message_id = visitor_msg.id
    # The agent is authorized to store the conversation and notify the owner
    # as soon as a client starts talking, not only on serious intent. The
    # email is queued in the outbox, never sent inside this request.
    if count == 0 and session.notified_at is None:
        session.notified_at = datetime.now(timezone.utc)
        session.last_owner_notified_at = session.notified_at
        _enqueue_new_visitor(db, "A visitor started talking to your profile agent",
                             f"Language: {lang}\nFirst message: {text[:500]}\n"
                             "The conversation is stored; open the admin dashboard to take over, "
                             "or the agent will focus on the work essentials and record the request.")
    state = dict(session.state or {})
    intake = dict(state.get("intake") or {})
    reply = None
    lead_created = False
    prepared = None
    prepared_suffix = ""

    if session.mode == "owner":
        now = datetime.now(timezone.utc)
        last = session.last_owner_notified_at
        if last is not None and last.tzinfo is None:
            last = last.replace(tzinfo=timezone.utc)
        if last is None or now - last >= timedelta(minutes=10):
            session.last_owner_notified_at = now
            enqueue_owner(db, "New visitor message in your profile agent chat",
                          f"Session #{session.id} ({lang}): {text[:500]}\n"
                          "Open the admin dashboard to reply.")
        if not session.owner_ack_sent:
            session.owner_ack_sent = True
            reply = ("وصلت رسالتك لإيبان مباشرة، وهو بيرد عليك هنا." if lang == "ar"
                     else "Your message reached Eban directly; he will reply here.")
        else:
            reply = None
    elif svc.is_forbidden(text):
        reply = svc.forbidden_reply(lang)
    elif state.get("awaiting_confirmation"):
        edit = svc.parse_field_edit(text)
        if edit:
            field, value = edit
            if field == "contact" and not svc.valid_contact(value):
                reply = ("وسيلة التواصل مش صحيحة. اكتب إيميل صحيح أو رقم هاتف/واتساب صحيح، وبعدها أكد الإرسال."
                         if lang == "ar" else
                         "That contact doesn't look valid. Write a valid email or phone/WhatsApp number, then confirm sending.")
            else:
                intake[field] = value[:1000]
                state = {"intake": intake, "awaiting_confirmation": True}
                reply = svc.summary_text(intake, lang)
        elif svc.confirmation(text) == "yes":
            cls = svc.classify(intake)
            lead = AgentLead(session_id=session.id, summary=svc.summary_text(intake, lang),
                             draft_reply=svc.draft_reply(intake, lang), **cls,
                             **{k: str(intake.get(k) or "") for k in svc.INTAKE_FIELDS})
            db.add(lead)
            db.flush()
            lead_created = True
            state = {"lead_id": lead.id}
            enqueue_owner(db, f"New classified portfolio lead #{lead.id} ({cls['priority']})",
                          f"{lead.summary}\n\nPriority: {cls['priority']} · Fit: {cls['fit']} · "
                          f"Seriousness: {cls['seriousness']}\nReview in the admin dashboard. "
                          "No price, date, or acceptance was promised.")
            reply = ("تم، وصل طلبك لإيبان مصنّفاً وجاهزاً للمراجعة، وهو بيرد عليك بنفسه بالقرار النهائي."
                     if lang == "ar" else
                     "Done — your request reached Eban classified and ready for review. He will reply himself with the final decision.")
        elif svc.confirmation(text) == "no" or svc.is_cancel(text):
            state = {}
            reply = ("تمام، ما أرسلت شي. بقدر أساعدك بشي تاني أو نبدأ من جديد."
                     if lang == "ar" else "Okay, nothing was sent. I can help with something else or start again.")
        else:
            state = {"intake": intake, "awaiting_confirmation": True}
            reply = ("مش واضح إذا بدك أرسله.\n" if lang == "ar" else "I didn't catch whether to send it.\n") + svc.summary_text(intake, lang)
    elif state.get("intake_field"):
        field = state["intake_field"]
        if svc.is_cancel(text):
            state = {}
            reply = ("تمام، ما أرسلت شي. بقدر أساعدك بشي تاني أو نبدأ من جديد."
                     if lang == "ar" else "Okay, nothing was sent. I can help with something else or start again.")
        elif svc.is_question(text):
            prepared = agent_brain.prepare_answer(db, text, lang, [])
            if not prepared.get("fallback"):
                prepared["fallback"] = svc.knowledge_answer(db, text, lang)
            state = {"intake": intake, "intake_field": field}
            prepared_suffix = "\n\n" + svc.QUESTIONS[lang][field]
        elif field == "contact" and not svc.valid_contact(text):
            state = {"intake": intake, "intake_field": field}
            reply = ("وسيلة التواصل مش صحيحة. اكتب إيميل صحيح أو رقم هاتف/واتساب صحيح."
                     if lang == "ar" else
                     "That contact doesn't look valid. Write a valid email or phone/WhatsApp number.")
        else:
            intake[field] = text[:1000]
            nxt = svc.next_intake_field(intake)
            if nxt:
                state = {"intake": intake, "intake_field": nxt}
                reply = svc.QUESTIONS[lang][nxt]
            else:
                state = {"intake": intake, "awaiting_confirmation": True}
                reply = svc.summary_text(intake, lang)
    elif svc.asks_commitment(text) or svc.wants_intake(text):
        if session.notified_at is None:
            session.notified_at = datetime.now(timezone.utc)
            session.last_owner_notified_at = session.notified_at
            _enqueue_new_visitor(db, "A serious visitor started talking to your profile agent",
                                 f"Language: {lang}\nFirst message: {text[:500]}\n"
                                 "Open the admin dashboard to take over, or the agent will record and classify the request.")
        intake.setdefault("initial_message", text[:500])
        first = svc.next_intake_field(intake)
        state = {"intake": intake, "intake_field": first}
        prefix = svc.commitment_reply(lang) + "\n" if svc.asks_commitment(text) else ""
        reply = prefix + svc.QUESTIONS[lang][first]
    else:
        history_rows = (db.query(AgentMessage).filter(AgentMessage.session_id == session.id,
                                                       AgentMessage.id != visitor_msg.id)
                        .order_by(AgentMessage.id.desc()).limit(10).all())
        history = [{"role": r.role, "content": r.content} for r in reversed(history_rows)]
        prepared = agent_brain.prepare_answer(db, text, lang, history)
        if not prepared.get("fallback"):
            prepared["fallback"] = svc.knowledge_answer(db, text, lang)
        if count + 1 >= svc.FOCUS_STEER_AFTER:
            prepared_suffix = svc.FOCUS_STEER[lang]

    if prepared is not None:
        # Persist the visitor message, notifications and rate hits, reserve
        # against the daily provider cap, then end the DB transaction before
        # any provider call. The deterministic fallback covers cap/timeout.
        session.state = state
        db.commit()
        allow_provider = _reserve_llm_call(db)
        db.rollback()
        answer = agent_brain.complete_prepared(prepared, lang, allow_provider=allow_provider)
        if not answer:
            answer = ("ما عندي جواب منشور عن هاد السؤال، وما بدي أخترع. بقدر أستلم طلبك أو سؤالك وأوصله لإيبان — اكتب «بدي أطلب مشروع»."
                      if lang == "ar" else
                      "I don't have a published answer for that and won't invent one. I can record your request for Eban — write 'I want to request a project'.")
            if prepared_suffix.startswith("\n\n"):
                answer = ("ما عندي جواب منشور عن هاد السؤال، وما بدي أخترع." if lang == "ar"
                          else "I don't have a published answer for that and won't invent one.")
        reply = answer + prepared_suffix
        session = db.get(AgentSession, session_id)
        visitor_msg = db.get(AgentMessage, visitor_message_id)

    session.state = state
    reply_msg = _add(db, session, "agent", reply) if reply else None
    db.flush()
    result = {"reply": reply, "language": lang, "lead_created": lead_created, "mode": session.mode,
              "visitor_message_id": visitor_msg.id,
              "reply_message_id": reply_msg.id if reply_msg else None}
    if payload.client_message_id:
        visitor_msg.response_payload = result
    db.commit()
    return result


@public_router.get("/messages")
def poll_messages(after_id: int = 0, limit: int = Query(default=100, ge=1, le=200),
                  x_agent_session: str = Header(default="", alias="X-Agent-Session"),
                  db: Session = Depends(get_db)):
    if not x_agent_session:
        raise HTTPException(status_code=401, detail="Missing agent session header")
    session = _session(db, x_agent_session, allow_closed=True)
    rows = (db.query(AgentMessage).filter(AgentMessage.session_id == session.id,
                                          AgentMessage.id > after_id)
            .order_by(AgentMessage.id.asc()).limit(limit).all())
    return {"mode": session.mode, "language": session.language,
            "items": [_message_dict(r) for r in rows]}


def _lead_dict(lead: AgentLead) -> dict:
    return {k: getattr(lead, k) for k in
            ("id", "session_id", "name", "contact", "request_type", "description", "timeline",
             "summary", "priority", "fit", "seriousness", "status", "draft_reply")}
    # created_at appended by caller when needed


@admin_router.get("/leads")
def list_leads(status: str | None = None, page: int = Query(1, ge=1, le=1000),
               page_size: int = Query(20, ge=1, le=100), db: Session = Depends(get_db)):
    query = db.query(AgentLead)
    if status:
        query = query.filter(AgentLead.status == status)
    total = query.count()
    rows = (query.order_by(AgentLead.created_at.desc(), AgentLead.id.desc())
            .offset((page - 1) * page_size).limit(page_size).all())
    return {"items": [{**_lead_dict(r), "created_at": r.created_at.isoformat() if r.created_at else None}
                      for r in rows], "total": total, "page": page, "page_size": page_size}


@admin_router.patch("/leads/{lead_id}")
def update_lead(lead_id: int, payload: LeadStatusInput, db: Session = Depends(get_db)):
    if payload.status not in {"new", "reviewing", "waiting_client", "accepted", "rejected", "deferred"}:
        raise HTTPException(status_code=422, detail="Invalid lead status")
    lead = db.get(AgentLead, lead_id)
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    lead.status = payload.status
    db.commit()
    return _lead_dict(lead)


@admin_router.get("/sessions")
def list_sessions(db: Session = Depends(get_db)):
    rows = db.query(AgentSession).order_by(AgentSession.updated_at.desc()).limit(100).all()
    items = []
    for r in rows:
        last = (db.query(AgentMessage).filter(AgentMessage.session_id == r.id)
                .order_by(AgentMessage.id.desc()).first())
        unread = (db.query(AgentMessage)
                  .filter(AgentMessage.session_id == r.id, AgentMessage.role == "visitor",
                          AgentMessage.id > (r.owner_last_read_message_id or 0)).count())
        items.append({"id": r.id, "language": r.language, "mode": r.mode,
                      "created_at": r.created_at.isoformat() if r.created_at else None,
                      "updated_at": r.updated_at.isoformat() if r.updated_at else None,
                      "unread_count": unread,
                      "last_message": _message_dict(last) if last else None})
    return {"items": items}


@admin_router.get("/sessions/{session_id}/messages")
def session_messages(session_id: int, after_id: int = 0,
                     limit: int = Query(default=100, ge=1, le=200),
                     db: Session = Depends(get_db)):
    session = _admin_session(db, session_id)
    total = db.query(AgentMessage).filter(AgentMessage.session_id == session.id).count()
    rows = (db.query(AgentMessage).filter(AgentMessage.session_id == session.id,
                                          AgentMessage.id > after_id)
            .order_by(AgentMessage.id.asc()).limit(limit + 1).all())
    has_more = len(rows) > limit
    rows = rows[:limit]
    if rows:
        session.owner_last_read_message_id = max(session.owner_last_read_message_id or 0, rows[-1].id)
        db.commit()
    return {"session": {"id": session.id, "language": session.language, "mode": session.mode},
            "items": [_message_dict(r) for r in rows], "total": total,
            "has_more": has_more,
            "next_after_id": rows[-1].id if rows else after_id}


@admin_router.post("/sessions/{session_id}/takeover")
def takeover(session_id: int, db: Session = Depends(get_db)):
    session = _admin_session(db, session_id)
    if session.mode == "closed":
        raise HTTPException(status_code=409, detail="Session is closed")
    session.mode = "owner"
    session.owner_ack_sent = False
    msg = _add(db, session, "owner",
               "انضم إيبان للمحادثة." if session.language == "ar" else "Eban joined the conversation.")
    db.flush()
    result = {"id": session.id, "mode": session.mode, "message_id": msg.id}
    db.commit()
    return result


@admin_router.post("/sessions/{session_id}/reply")
def owner_reply(session_id: int, payload: OwnerReplyInput, db: Session = Depends(get_db)):
    session = _admin_session(db, session_id)
    if session.mode == "closed":
        raise HTTPException(status_code=409, detail="Session is closed")
    if session.mode != "owner":
        session.owner_ack_sent = False
    session.mode = "owner"
    msg = _add(db, session, "owner", payload.content.strip())
    db.flush()
    result = {"id": session.id, "mode": session.mode, "message_id": msg.id}
    db.commit()
    return result


@admin_router.post("/sessions/{session_id}/release")
def release(session_id: int, db: Session = Depends(get_db)):
    session = _admin_session(db, session_id)
    if session.mode == "closed":
        raise HTTPException(status_code=409, detail="Session is closed")
    session.mode = "agent"
    session.owner_ack_sent = False
    msg = _add(db, session, "agent",
               "رجع المساعد الذكي يكمل معك، وإيبان بيقدر ينضم بأي وقت."
               if session.language == "ar" else
               "The AI assistant is back with you; Eban can rejoin at any time.")
    db.flush()
    result = {"id": session.id, "mode": session.mode, "message_id": msg.id}
    db.commit()
    return result


@admin_router.post("/sessions/{session_id}/close")
def close(session_id: int, db: Session = Depends(get_db)):
    session = _admin_session(db, session_id)
    if session.mode != "closed":
        session.mode = "closed"
        msg = _add(db, session, "owner",
                   "أُغلقت هاي المحادثة. شكراً لتواصلك، بتقدر تبدأ محادثة جديدة بأي وقت."
                   if session.language == "ar" else
                   "This conversation is closed. Thanks for reaching out; you can start a new one any time.")
        db.flush()
        message_id = msg.id
    else:
        message_id = None
    result = {"id": session.id, "mode": session.mode, "message_id": message_id}
    db.commit()
    return result
