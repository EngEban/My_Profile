import hashlib
import hmac
import secrets
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_admin
from app.core.config import settings
from app.db.session import get_db
from app.models import AgentLead, AgentMessage, AgentSession
from app.services import agent as svc
from app.services import agent_brain
from app.services.content import rate_limit_exceeded, record_rate_limit_hit
from app.services.notifications import notify_owner

public_router = APIRouter(prefix="/public/agent", tags=["Profile Agent"])
admin_router = APIRouter(prefix="/admin/agent", tags=["Profile Agent Admin"],
                         dependencies=[Depends(get_current_admin)])


class SessionInput(BaseModel):
    language: str = Field(default="ar", max_length=5)


class MessageInput(BaseModel):
    session_token: str = Field(min_length=16, max_length=128)
    content: str = Field(min_length=1, max_length=2000)
    channel: str = Field(default="text", max_length=10)


class LeadStatusInput(BaseModel):
    status: str = Field(max_length=30)


class OwnerReplyInput(BaseModel):
    content: str = Field(min_length=1, max_length=2000)


def _hash(value: str) -> str:
    return hmac.new(settings.secret_key.encode(), value.encode(), hashlib.sha256).hexdigest()


def _session(db: Session, token: str) -> AgentSession:
    row = db.query(AgentSession).filter(AgentSession.token_hash == _hash(token)).first()
    if not row or row.mode == "closed":
        raise HTTPException(status_code=404, detail="Session not found")
    return row


def _add(db, session, role, content, channel="text"):
    msg = AgentMessage(session_id=session.id, role=role, content=content, channel=channel)
    db.add(msg)
    return msg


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
    _add(db, session, "agent", greeting)
    db.commit()
    return {"session_token": token, "language": lang, "greeting": greeting,
            "suggestions": (["شو خدماتك؟", "اعرض مشاريع الذكاء الاصطناعي", "بدي أطلب مشروع"]
                            if lang == "ar" else
                            ["What are your services?", "Show AI projects", "I want to request a project"])}


@public_router.post("/message")
def send_message(payload: MessageInput, db: Session = Depends(get_db)):
    if not settings.agent_enabled:
        raise HTTPException(status_code=503, detail="Agent is disabled")
    session = _session(db, payload.session_token)
    count = db.query(AgentMessage).filter(AgentMessage.session_id == session.id,
                                          AgentMessage.role == "visitor").count()
    if count >= settings.agent_max_messages_per_session:
        raise HTTPException(status_code=429, detail="Session message limit reached. Please use the contact form.")
    text = payload.content.strip()
    lang = svc.detect_language(text, session.language)
    session.language = lang
    _add(db, session, "visitor", text, "voice" if payload.channel == "voice" else "text")
    # The agent is authorized to store the conversation and notify the owner
    # as soon as a client starts talking, not only on serious intent.
    if count == 0 and session.notified_at is None:
        session.notified_at = datetime.now(timezone.utc)
        notify_owner("A visitor started talking to your profile agent",
                     f"Language: {lang}\nFirst message: {text[:500]}\n"
                     "The conversation is stored; open the admin dashboard to take over, "
                     "or the agent will focus on the work essentials and record the request.")
    state = dict(session.state or {})
    intake = dict(state.get("intake") or {})
    reply = None
    lead_created = False

    if session.mode == "owner":
        reply = ("وصلت رسالتك لإيبان مباشرة، وهو بيرد عليك هنا." if lang == "ar"
                 else "Your message reached Eban directly; he will reply here.")
    elif svc.is_forbidden(text):
        reply = svc.forbidden_reply(lang)
    elif state.get("awaiting_confirmation"):
        if svc.is_confirmation(text):
            cls = svc.classify(intake)
            lead = AgentLead(session_id=session.id, summary=svc.summary_text(intake, lang),
                             draft_reply=svc.draft_reply(intake, lang), **cls,
                             **{k: str(intake.get(k) or "") for k in svc.INTAKE_FIELDS})
            db.add(lead)
            db.flush()
            lead_created = True
            state = {"lead_id": lead.id}
            notify_owner(f"New classified portfolio lead #{lead.id} ({cls['priority']})",
                         f"{lead.summary}\n\nPriority: {cls['priority']} · Fit: {cls['fit']} · "
                         f"Seriousness: {cls['seriousness']}\nReview in the admin dashboard. "
                         "No price, date, or acceptance was promised.")
            reply = ("تم، وصل طلبك لإيبان مصنّفاً وجاهزاً للمراجعة، وهو بيرد عليك بنفسه بالقرار النهائي."
                     if lang == "ar" else
                     "Done — your request reached Eban classified and ready for review. He will reply himself with the final decision.")
        else:
            state = {}
            reply = ("تمام، ما أرسلت شي. بقدر أساعدك بشي تاني أو نبدأ من جديد."
                     if lang == "ar" else "Okay, nothing was sent. I can help with something else or start again.")
    elif state.get("intake_field"):
        intake[state["intake_field"]] = text[:1000]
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
            notify_owner("A serious visitor started talking to your profile agent",
                         f"Language: {lang}\nFirst message: {text[:500]}\n"
                         "Open the admin dashboard to take over, or the agent will record and classify the request.")
        intake.setdefault("initial_message", text[:500])
        first = svc.next_intake_field(intake)
        state = {"intake": intake, "intake_field": first}
        prefix = svc.commitment_reply(lang) + "\n" if svc.asks_commitment(text) else ""
        reply = prefix + svc.QUESTIONS[lang][first]
    else:
        history_rows = (db.query(AgentMessage).filter(AgentMessage.session_id == session.id)
                        .order_by(AgentMessage.id.desc()).limit(11).all())
        history = [{"role": r.role, "content": r.content} for r in reversed(history_rows[:-1])]
        reply = agent_brain.answer(db, text, lang, history) or svc.knowledge_answer(db, text, lang) or (
            "ما عندي جواب منشور عن هاد السؤال، وما بدي أخترع. بقدر أستلم طلبك أو سؤالك وأوصله لإيبان — اكتب «بدي أطلب مشروع»."
            if lang == "ar" else
            "I don't have a published answer for that and won't invent one. I can record your request for Eban — write 'I want to request a project'.")
        if count + 1 >= svc.FOCUS_STEER_AFTER:
            reply += svc.FOCUS_STEER[lang]

    session.state = state
    _add(db, session, "agent", reply)
    db.commit()
    return {"reply": reply, "language": lang, "lead_created": lead_created, "mode": session.mode}


@public_router.get("/messages")
def poll_messages(session_token: str, after_id: int = 0, db: Session = Depends(get_db)):
    session = _session(db, session_token)
    rows = (db.query(AgentMessage).filter(AgentMessage.session_id == session.id,
                                          AgentMessage.id > after_id)
            .order_by(AgentMessage.id.asc()).limit(100).all())
    return {"mode": session.mode,
            "items": [{"id": r.id, "role": r.role, "content": r.content, "channel": r.channel} for r in rows]}


def _lead_dict(lead: AgentLead) -> dict:
    return {k: getattr(lead, k) for k in
            ("id", "session_id", "name", "contact", "request_type", "description", "timeline",
             "summary", "priority", "fit", "seriousness", "status", "draft_reply")}
    # created_at appended by caller when needed


@admin_router.get("/leads")
def list_leads(status: str | None = None, db: Session = Depends(get_db)):
    query = db.query(AgentLead)
    if status:
        query = query.filter(AgentLead.status == status)
    rows = query.order_by(AgentLead.created_at.desc()).limit(200).all()
    return {"items": [{**_lead_dict(r), "created_at": r.created_at.isoformat() if r.created_at else None}
                      for r in rows], "total": len(rows)}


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
    rows = db.query(AgentSession).order_by(AgentSession.created_at.desc()).limit(100).all()
    return {"items": [{"id": r.id, "language": r.language, "mode": r.mode,
                       "created_at": r.created_at.isoformat() if r.created_at else None} for r in rows]}


@admin_router.post("/sessions/{session_id}/takeover")
def takeover(session_id: int, db: Session = Depends(get_db)):
    session = db.get(AgentSession, session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    session.mode = "owner"
    _add(db, session, "owner", "انضم إيبان للمحادثة." if session.language == "ar" else "Eban joined the conversation.")
    db.commit()
    return {"id": session.id, "mode": session.mode}


@admin_router.post("/sessions/{session_id}/reply")
def owner_reply(session_id: int, payload: OwnerReplyInput, db: Session = Depends(get_db)):
    session = db.get(AgentSession, session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    session.mode = "owner"
    _add(db, session, "owner", payload.content.strip())
    db.commit()
    return {"id": session.id, "mode": session.mode}
