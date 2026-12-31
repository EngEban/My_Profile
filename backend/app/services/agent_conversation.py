
"""Public profile-agent conversation orchestration.

Route handlers stay thin: this module owns session creation, idempotency,
rate limits, owner-mode handling, intake state transitions, notifications,
and the transaction boundary around optional provider calls.
"""
import secrets
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import cast

from fastapi import HTTPException
from sqlalchemy import CursorResult, String, select, update
from sqlalchemy import cast as sa_cast
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import AgentLead, AgentLlmUsage, AgentMessage, AgentSession
from app.services import agent as svc
from app.services import agent_brain
from app.services.agent_common import (
    add_message,
    enqueue_new_visitor,
    get_session,
    hash_value,
    message_dict,
)
from app.services.content import try_acquire_rate_limit
from app.services.notifications import enqueue_owner

Notify = Callable[..., object]


@dataclass(frozen=True)
class MessageCommand:
    session_token: str
    content: str
    channel: str = "text"
    client_message_id: str | None = None


@dataclass
class ConversationOutcome:
    reply: str | None
    state: dict
    lead_created: bool = False
    prepared: dict | None = None
    prepared_suffix: str = ""
    committed: bool = False


@dataclass
class _Turn:
    db: Session
    session: AgentSession
    text: str
    lang: str
    state: dict
    intake: dict
    visitor_count: int
    visitor_message: AgentMessage
    notify_new_visitor: Notify
    notify_owner: Notify


def _control(db: Session) -> dict:
    from app.services.agent_control import refresh_snapshot
    return refresh_snapshot(db)


def _llm_available(db: Session) -> bool:
    from app.services.agent_providers import load_chain
    return bool(load_chain(db))


def start_session(db: Session, language: str, ip: str) -> dict:
    snap = _control(db)
    if not snap["enabled"]:
        raise HTTPException(status_code=503, detail="Agent is disabled")
    ip_hash = hash_value(ip)
    if try_acquire_rate_limit(db, [("agent_session", ip_hash, 20, 3600)]) is None:
        raise HTTPException(status_code=429, detail="Too many sessions. Please try again later.")
    token = secrets.token_urlsafe(32)
    lang = "ar" if language.startswith("ar") else "en"
    session = AgentSession(token_hash=hash_value(token), language=lang, state={}, ip_hash=ip_hash)
    db.add(session)
    db.flush()
    greeting = svc.DISCLAIMER[lang]
    greeting_msg = add_message(db, session, "agent", greeting)
    db.flush()
    greeting_id = greeting_msg.id
    db.commit()
    return {"session_token": token, "language": lang, "greeting": greeting,
            "llm_enabled": _llm_available(db),
            "greeting_message_id": greeting_id,
            "suggestions": (["شو خدماتك؟", "اعرض مشاريع الذكاء الاصطناعي", "بدي أطلب مشروع"]
                            if lang == "ar" else
                            ["What are your services?", "Show AI projects", "I want to request a project"])}


def poll_messages(db: Session, token: str, after_id: int, limit: int) -> dict:
    if not _control(db)["enabled"]:
        raise HTTPException(status_code=503, detail="Agent is disabled")
    if not token:
        raise HTTPException(status_code=401, detail="Missing agent session header")
    session = get_session(db, token, allow_closed=True)
    rows = (db.query(AgentMessage).filter(AgentMessage.session_id == session.id,
                                          AgentMessage.id > after_id)
            .order_by(AgentMessage.id.asc()).limit(limit).all())
    return {"mode": session.mode, "language": session.language,
            "items": [message_dict(r) for r in rows]}


def _reserve_llm_call(db: Session, provider_id: int | None = None,
                      daily_cap: int | None = None) -> bool:
    """Atomically reserve one provider call against today's cap.

    Dashboard providers reserve against their own per-provider cap;
    the env fallback provider keeps the global env cap.
    """
    if provider_id is not None:
        from app.services.agent_providers import reserve_provider_call
        return reserve_provider_call(db, provider_id, daily_cap or 200)
    if not (settings.agent_llm_enabled and settings.agent_llm_api_key
            and settings.agent_llm_model):
        return False
    day = datetime.now(UTC).date().isoformat()
    if db.get(AgentLlmUsage, day) is None:
        try:
            db.add(AgentLlmUsage(day=day, calls=0))
            db.commit()
        except IntegrityError:
            db.rollback()
    result = cast("CursorResult", db.execute(
        update(AgentLlmUsage)
        .where(AgentLlmUsage.day == day,
               AgentLlmUsage.calls < settings.agent_llm_daily_call_cap)
        .values(calls=AgentLlmUsage.calls + 1)
    ))
    db.commit()
    return result.rowcount == 1


def _duplicate_result(db: Session, session_id: int, client_message_id: str | None):
    if not client_message_id:
        return None
    existing = (db.query(AgentMessage)
                .filter(AgentMessage.session_id == session_id,
                        AgentMessage.client_message_id == client_message_id)
                .first())
    if existing is None:
        return None
    if existing.response_payload and existing.response_payload.get("status") != "processing":
        return {**existing.response_payload, "duplicate": True}
    started = None
    if existing.response_payload:
        raw = existing.response_payload.get("started_at")
        if isinstance(raw, str):
            try:
                started = datetime.fromisoformat(raw)
            except ValueError:
                started = None
    if started is None:
        started = existing.created_at
    if started is not None and started.tzinfo is None:
        started = started.replace(tzinfo=UTC)
    if started is not None and datetime.now(UTC) - started > timedelta(seconds=60):
        # Stale processing (e.g. the process died mid-provider-call):
        # reprocess the same visitor message instead of 409 forever.
        return {"_stale_visitor_message_id": existing.id}
    raise HTTPException(status_code=409,
                        detail="Message is still being processed; retry shortly.")


def _enforce_limits(db: Session, session: AgentSession, ip: str) -> int:
    count = db.query(AgentMessage).filter(AgentMessage.session_id == session.id,
                                          AgentMessage.role == "visitor").count()
    snap = _control(db)
    if count >= snap["max_messages_per_session"]:
        raise HTTPException(status_code=429, detail="Session message limit reached. Please use the contact form.")
    ip_key = hash_value(ip)
    session_key = hash_value(f"agent-session:{session.id}")
    if try_acquire_rate_limit(
            db, [("agent_message_ip", ip_key, snap["message_ip_limit"],
                  snap["message_ip_window_seconds"]),
                 ("agent_message_session", session_key,
                  snap["message_session_limit"],
                  snap["message_session_window_seconds"])],
            commit=False) is None:
        raise HTTPException(status_code=429, detail="Too many messages. Please try again later.")
    return count


def _record_visitor_message(db, session, command, text, lang):
    prior_state = dict(session.state or {})
    if (not (prior_state.get("intake_field") or prior_state.get("awaiting_confirmation"))
            or svc.is_question(text) or svc.asks_commitment(text)):
        # Outside intake the visitor may switch language. During intake,
        # emails, phone numbers, URLs and names must never switch it —
        # but a genuine question in the other language is answered in
        # that language (Arabic question -> Arabic answer).
        lang = svc.detect_language(text, session.language)
        session.language = lang
    visitor_msg = add_message(db, session, "visitor", text,
                              "voice" if command.channel == "voice" else "text",
                              client_message_id=command.client_message_id)
    if command.client_message_id:
        visitor_msg.response_payload = {"status": "processing"}
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        duplicate = _duplicate_result(db, session.id, command.client_message_id)
        if duplicate is not None:
            return lang, None, duplicate
        raise HTTPException(status_code=409,
                            detail="Message is still being processed; retry shortly.") from None
    return lang, visitor_msg, None


def _queue_new_visitor(turn: _Turn, subject: str, body: str) -> bool:
    """Queue the new-visitor email; mark notified only if it queued.

    enqueue returns None when SMTP is unconfigured or the global
    throttle is exhausted. Marking notified_at anyway would lose the
    notification silently and block every later retry.
    """
    queued = turn.notify_new_visitor(turn.db, subject, body)
    if queued:
        now = datetime.now(UTC)
        turn.session.notified_at = now
        turn.session.last_owner_notified_at = now
        return True
    return False


def _notify_first_visitor(turn: _Turn) -> None:
    if turn.visitor_count == 0 and turn.session.notified_at is None:
        _queue_new_visitor(
            turn, "A visitor started talking to your profile agent",
            f"Language: {turn.lang}\nFirst message: {turn.text[:500]}\n"
            "The conversation is stored; open the admin dashboard to take over, "
            "or the agent will focus on the work essentials and record the request.")


def _handle_owner_mode(turn: _Turn) -> ConversationOutcome:
    now = datetime.now(UTC)
    last = turn.session.last_owner_notified_at
    if last is not None and last.tzinfo is None:
        last = last.replace(tzinfo=UTC)
    if last is None or now - last >= timedelta(minutes=10):
        queued = turn.notify_owner(
            turn.db, "New visitor message in your profile agent chat",
            f"Session #{turn.session.id} ({turn.lang}): {turn.text[:500]}\n"
            "Open the admin dashboard to reply.")
        if queued:
            turn.session.last_owner_notified_at = now
    reply = None
    if not turn.session.owner_ack_sent:
        turn.session.owner_ack_sent = True
        reply = ("وصلت رسالتك لإيبان مباشرة، وهو بيرد عليك هنا." if turn.lang == "ar"
                 else "Your message reached Eban directly; he will reply here.")
    return ConversationOutcome(reply=reply, state=turn.state)


def _cancel_outcome(lang: str) -> ConversationOutcome:
    return ConversationOutcome(
        reply=("تمام، ما أرسلت شي. بقدر أساعدك بشي تاني أو نبدأ من جديد."
               if lang == "ar" else
               "Okay, nothing was sent. I can help with something else or start again."),
        state={})


def _field_attempts(turn: _Turn, field_name: str) -> int:
    attempts = turn.state.get("intake_attempts") or {}
    try:
        return int(attempts.get(field_name) or 0)
    except (TypeError, ValueError):
        return 0


def _state_with_attempt(turn: _Turn, field_name: str) -> dict:
    attempts = dict(turn.state.get("intake_attempts") or {})
    attempts[field_name] = _field_attempts(turn, field_name) + 1
    return {"intake": turn.intake, "intake_field": field_name,
            "intake_attempts": attempts}


def _store_intake_field(turn: _Turn, field_name: str, value: str,
                        partial: bool = False) -> ConversationOutcome:
    turn.intake[field_name] = value[:1000]
    if partial:
        partial_fields = list(turn.intake.get("_partial_fields") or [])
        if field_name not in partial_fields:
            partial_fields.append(field_name)
        turn.intake["_partial_fields"] = partial_fields
    attempts = dict(turn.state.get("intake_attempts") or {})
    attempts.pop(field_name, None)
    next_field = svc.next_intake_field(turn.intake)
    if next_field:
        return ConversationOutcome(
            reply=svc.QUESTIONS[turn.lang][next_field],
            state={"intake": turn.intake, "intake_field": next_field,
                   "intake_attempts": attempts})
    return ConversationOutcome(
        reply=svc.summary_text(turn.intake, turn.lang),
        state={"intake": turn.intake, "awaiting_confirmation": True,
               "intake_attempts": attempts})


def _handle_confirmation(turn: _Turn) -> ConversationOutcome:
    edit = svc.parse_field_edit(turn.text)
    if edit:
        field_name, value = edit
        if field_name == "contact":
            extracted = svc.extract_contact(value)
            if not extracted:
                return ConversationOutcome(
                    reply=("وسيلة التواصل مش صحيحة. اكتب إيميل صحيح أو رقم هاتف/واتساب صحيح، وبعدها أكد الإرسال."
                           if turn.lang == "ar" else
                           "That contact doesn't look valid. Write a valid email or phone/WhatsApp number, then confirm sending."),
                    state=turn.state)
            value = extracted
        turn.intake[field_name] = value[:1000]
        partial_fields = [f for f in (turn.intake.get("_partial_fields") or [])
                          if f != field_name]
        if partial_fields:
            turn.intake["_partial_fields"] = partial_fields
        else:
            turn.intake.pop("_partial_fields", None)
        state = {"intake": turn.intake, "awaiting_confirmation": True}
        return ConversationOutcome(reply=svc.summary_text(turn.intake, turn.lang), state=state)
    if svc.confirmation(turn.text) == "yes":
        done_reply = ("تم، وصل طلبك لإيبان مصنّفاً وجاهزاً للمراجعة، وهو بيرد عليك بنفسه بالقرار النهائي."
                      if turn.lang == "ar" else
                      "Done — your request reached Eban classified and ready for review. He will reply himself with the final decision.")
        # Idempotency is tied to this intake, not to session history:
        # a repeated confirmation of the same intake returns its lead,
        # while a later intake in the same session creates a new one.
        intake_key = str(turn.intake.get("_intake_id") or "") or secrets.token_hex(16)
        existing = (turn.db.query(AgentLead)
                    .filter(AgentLead.session_id == turn.session.id,
                            AgentLead.intake_key == intake_key).first())
        if existing is not None:
            return ConversationOutcome(reply=done_reply,
                                       state={"lead_id": existing.id},
                                       lead_created=True)
        cls = svc.classify(turn.intake)
        lead = AgentLead(session_id=turn.session.id, intake_key=intake_key,
                         summary=svc.summary_text(turn.intake, turn.lang),
                         draft_reply=svc.draft_reply(turn.intake, turn.lang), **cls,
                         **{k: str(turn.intake.get(k) or "") for k in svc.INTAKE_FIELDS})
        try:
            # Savepoint: a concurrent confirmation of the same intake
            # hits the unique (session_id, intake_key) index; roll back
            # only this lead + its notification, keep the visitor turn.
            with turn.db.begin_nested():
                turn.db.add(lead)
                turn.db.flush()
                turn.notify_owner(
                    turn.db, f"New classified portfolio lead #{lead.id} ({cls['priority']})",
                    f"{lead.summary}\n\nPriority: {cls['priority']} · Fit: {cls['fit']} · "
                    f"Seriousness: {cls['seriousness']}\nReview in the admin dashboard. "
                    "No price, date, or acceptance was promised.")
        except IntegrityError:
            existing = (turn.db.query(AgentLead)
                        .filter(AgentLead.session_id == turn.session.id,
                                AgentLead.intake_key == intake_key).first())
            if existing is None:
                raise
            return ConversationOutcome(reply=done_reply,
                                       state={"lead_id": existing.id},
                                       lead_created=True)
        return ConversationOutcome(reply=done_reply,
                                   state={"lead_id": lead.id},
                                   lead_created=True)
    if svc.confirmation(turn.text) == "no" or svc.is_cancel(turn.text):
        return _cancel_outcome(turn.lang)
    if svc.asks_commitment(turn.text):
        # Fixed commitment reply in code; the model is never called
        # for a price/deadline/acceptance question.
        state = {"intake": turn.intake, "awaiting_confirmation": True}
        return ConversationOutcome(
            reply=svc.commitment_reply(turn.lang, turn.text) + "\n\n"
            + svc.summary_text(turn.intake, turn.lang), state=state)
    if svc.is_question(turn.text):
        prepared = agent_brain.prepare_answer(turn.db, turn.text, turn.lang, [])
        if not prepared.get("fallback"):
            prepared["fallback"] = svc.knowledge_answer(turn.db, turn.text, turn.lang)
        return ConversationOutcome(
            reply=None,
            state={"intake": turn.intake, "awaiting_confirmation": True},
            prepared=prepared,
            prepared_suffix="\n\n" + svc.summary_text(turn.intake, turn.lang))
    state = {"intake": turn.intake, "awaiting_confirmation": True}
    prefix = "مش واضح إذا بدك أرسله.\n" if turn.lang == "ar" else "I didn't catch whether to send it.\n"
    return ConversationOutcome(reply=prefix + svc.summary_text(turn.intake, turn.lang), state=state)


def _handle_intake_field(turn: _Turn) -> ConversationOutcome:
    field_name = turn.state["intake_field"]
    if svc.is_cancel(turn.text):
        return _cancel_outcome(turn.lang)
    # The pending field is the default interpretation. Only a strong
    # question signal interrupts intake, and never more than twice for
    # the same field: on the third non-answer the text is stored and
    # the eventual lead is marked partial instead of trapping the visitor.
    if svc.asks_commitment(turn.text):
        return ConversationOutcome(
            reply=svc.commitment_reply(turn.lang, turn.text) + "\n\n"
            + svc.QUESTIONS[turn.lang][field_name],
            state={"intake": turn.intake, "intake_field": field_name,
                   "intake_attempts": dict(turn.state.get("intake_attempts") or {})})
    if svc.is_question(turn.text):
        if _field_attempts(turn, field_name) >= 2:
            return _store_intake_field(turn, field_name, turn.text, partial=True)
        prepared = agent_brain.prepare_answer(turn.db, turn.text, turn.lang, [])
        if not prepared.get("fallback"):
            prepared["fallback"] = svc.knowledge_answer(turn.db, turn.text, turn.lang)
        return ConversationOutcome(
            reply=None, state=_state_with_attempt(turn, field_name),
            prepared=prepared, prepared_suffix="\n\n" + svc.QUESTIONS[turn.lang][field_name])
    if field_name == "contact":
        extracted = svc.extract_contact(turn.text)
        if not extracted:
            if _field_attempts(turn, field_name) >= 2:
                return _store_intake_field(turn, field_name, turn.text, partial=True)
            return ConversationOutcome(
                reply=("وسيلة التواصل مش صحيحة. اكتب إيميل صحيح أو رقم هاتف/واتساب صحيح."
                       if turn.lang == "ar" else
                       "That contact doesn't look valid. Write a valid email or phone/WhatsApp number."),
                state=_state_with_attempt(turn, field_name))
        return _store_intake_field(turn, field_name, extracted)
    return _store_intake_field(turn, field_name, turn.text)


def _handle_new_intake(turn: _Turn) -> ConversationOutcome:
    if turn.session.notified_at is None and turn.visitor_count > 0:
        _queue_new_visitor(
            turn, "A serious visitor started talking to your profile agent",
            f"Language: {turn.lang}\nFirst message: {turn.text[:500]}\n"
            "Open the admin dashboard to take over, or the agent will record and classify the request.")
    # A fresh intake gets a fresh idempotency key, so confirming it
    # creates a new lead even if this session produced one before.
    turn.intake["_intake_id"] = secrets.token_hex(16)
    turn.intake.setdefault("initial_message", turn.text[:500])
    first = svc.next_intake_field(turn.intake) or "description"
    prefix = svc.commitment_reply(turn.lang, turn.text) + "\n" if svc.asks_commitment(turn.text) else ""
    return ConversationOutcome(
        reply=prefix + svc.QUESTIONS[turn.lang][first],
        state={"intake": turn.intake, "intake_field": first})


def _prepare_general_answer(turn: _Turn) -> ConversationOutcome:
    history_rows = (turn.db.query(AgentMessage)
                    .filter(AgentMessage.session_id == turn.session.id,
                            AgentMessage.id != turn.visitor_message.id)
                    .order_by(AgentMessage.id.desc()).limit(10).all())
    history = [{"role": r.role, "content": r.content} for r in reversed(history_rows)]
    prepared = agent_brain.prepare_answer(turn.db, turn.text, turn.lang, history)
    if not prepared.get("fallback"):
        prepared["fallback"] = svc.knowledge_answer(turn.db, turn.text, turn.lang)
    state = {k: v for k, v in turn.state.items() if k != "pending_intake_offer"}
    suffix = ""
    fallback = prepared.get("fallback") or ""
    already_offered = any(marker in fallback for marker in
                          ("أسجّل طلبك", "أسجل طلبك", "record your request"))
    if turn.visitor_count + 1 >= svc.FOCUS_STEER_AFTER:
        suffix = svc.FOCUS_STEER[turn.lang]
    elif svc.might_want_intake(turn.text) and not already_offered:
        # Unsure intent: answer the question, offer once to record a
        # request, and only switch state if the visitor says yes next.
        suffix = svc.INTAKE_OFFER[turn.lang]
        state["pending_intake_offer"] = True
    return ConversationOutcome(reply=None, state=state, prepared=prepared,
                               prepared_suffix=suffix)


def _route_turn(turn: _Turn) -> ConversationOutcome:
    if turn.session.mode == "owner":
        return _handle_owner_mode(turn)
    if svc.is_forbidden(turn.text):
        return ConversationOutcome(reply=svc.forbidden_reply(turn.lang), state=turn.state)
    if turn.state.get("awaiting_confirmation"):
        return _handle_confirmation(turn)
    if turn.state.get("lead_id") and svc.confirmation(turn.text) == "yes":
        # Parallel/retried confirmation of an already-created lead.
        return ConversationOutcome(
            reply=("طلبك وصل لإيبان من قبل، ما في داعي ترسله مرة تانية."
                   if turn.lang == "ar" else
                   "Your request already reached Eban; no need to send it again."),
            state=turn.state, lead_created=True)
    if turn.state.get("intake_field"):
        return _handle_intake_field(turn)
    if turn.state.get("pending_intake_offer"):
        if svc.confirmation(turn.text) == "yes":
            return _handle_new_intake(turn)
        if svc.confirmation(turn.text) == "no" or svc.is_cancel(turn.text):
            return _cancel_outcome(turn.lang)
        turn.state = {k: v for k, v in turn.state.items()
                      if k != "pending_intake_offer"}
    if svc.asks_commitment(turn.text) or svc.wants_intake(turn.text):
        return _handle_new_intake(turn)
    return _prepare_general_answer(turn)


def _fallback_answer(prepared, suffix, lang):
    answer = (prepared or {}).get("fallback")
    if answer:
        # Final choke point: deterministic fallback (FAQ/CMS excerpt)
        # passes the same commitment check as provider output. The
        # suffix (intake summary/offer) is code-generated, not checked.
        answer = agent_brain.sanitize_reply(answer, lang)
        if answer:
            return answer + suffix
    answer = ("ما عندي جواب منشور عن هاد السؤال، وما بدي أخترع. بقدر أستلم طلبك أو سؤالك وأوصله لإيبان — اكتب «بدي أطلب مشروع»."
              if lang == "ar" else
              "I don't have a published answer for that and won't invent one. I can record your request for Eban — write 'I want to request a project'.")
    if suffix.startswith("\n\n"):
        answer = ("ما عندي جواب منشور عن هاد السؤال، وما بدي أخترع." if lang == "ar"
                  else "I don't have a published answer for that and won't invent one.")
    return answer + suffix


def _state_version(state) -> int:
    value = (state or {}).get("_v")
    return value if isinstance(value, int) else 0


class _TurnSuperseded(Exception):
    """The turn lost the session CAS before anything was committed."""


def _finalize(db, session, visitor_msg, reply, lang, state,
              lead_created=False, client_message_id=None,
              drop_reply_if_not_agent=False, expected_version=None,
              expected_mode=None):
    """Commit one turn iff the session is still in the expected mode
    at the expected version (real compare-and-swap in SQL).

    Owner takeover/reply/release/close bump state_version and change
    mode atomically, so stale agent work can never finalize after a
    takeover. On CAS loss the whole uncommitted turn rolls back
    (lead/outbox included) and the result says ``superseded``; the
    visitor message id is reported only if that message actually
    exists in the database after the rollback — otherwise the caller
    retries the turn against fresh state instead of reporting a
    rolled-back message as accepted.
    """
    if expected_version is None:
        # The column is authoritative; state["_v"] is its legacy
        # mirror (backfilled by migration 0014, kept in sync here).
        expected_version = session.state_version or 0
    if expected_mode is None:
        expected_mode = session.mode
    if drop_reply_if_not_agent and expected_mode != "agent":
        reply = None
    result = cast("CursorResult", db.execute(
        update(AgentSession)
        .where(AgentSession.id == session.id,
               AgentSession.state_version == expected_version,
               AgentSession.mode == expected_mode)
        .values(state={**state, "_v": expected_version + 1},
                state_version=expected_version + 1)))
    if result.rowcount != 1:
        visitor_id = visitor_msg.id if visitor_msg is not None else None
        db.rollback()
        fresh = db.get(AgentSession, session.id)
        fresh_state = dict((fresh.state if fresh else None) or {})
        persisted = (visitor_id is not None
                     and db.get(AgentMessage, visitor_id) is not None)
        return {"reply": None, "language": lang,
                "lead_created": bool(fresh_state.get("lead_id")),
                "mode": fresh.mode if fresh else session.mode,
                "visitor_message_id": visitor_id if persisted else None,
                "reply_message_id": None, "superseded": True,
                "_visitor_persisted": persisted}
    session.state = {**state, "_v": expected_version + 1}
    session.state_version = expected_version + 1
    reply_msg = add_message(db, session, "agent", reply) if reply else None
    db.flush()
    result_payload = {"reply": reply, "language": lang,
                      "lead_created": lead_created, "mode": session.mode,
                      "visitor_message_id": visitor_msg.id,
                      "reply_message_id": reply_msg.id if reply_msg else None,
                      "superseded": False}
    if client_message_id:
        visitor_msg.response_payload = result_payload
    db.commit()
    return result_payload



def _terminalize_processing(db, visitor_message_id, reply, lang,
                            lead_created=False):
    """Persist a terminal outcome for a committed processing message.

    Used when the session has moved on (newer turn, takeover, close)
    so the old turn can no longer finalize against its snapshot:
    newer session state/version/mode are left untouched, a stale
    agent reply is dropped outside agent mode, and the conditional
    update on the still-processing payload makes concurrent recovery
    attempts converge on one stable result (loser rolls back its
    reply message and returns the winner's payload).

    The session row is locked with SELECT ... FOR UPDATE before the
    mode decision, serializing recovery against admin transitions
    (takeover/owner reply/release/close all UPDATE that row): if a
    transition commits first, recovery re-reads the new mode under
    the lock and inserts no agent reply; if recovery locks first,
    the transition waits until the terminal payload commits. The
    lock is held until commit. Lock order (session row, then
    message rows) matches _finalize and the admin transitions, so
    no lock-order inversion is introduced. On SQLite FOR UPDATE is
    a no-op and the conditional payload update still converges
    concurrent recovery; the authoritative race proof is the
    PostgreSQL concurrency test module.
    """
    db.rollback()
    visitor_msg = db.get(AgentMessage, visitor_message_id)
    if visitor_msg is None:
        raise HTTPException(status_code=409,
                            detail="Message is still being processed; retry shortly.")
    session = db.execute(
        select(AgentSession)
        .where(AgentSession.id == visitor_msg.session_id)
        .with_for_update()
        .execution_options(populate_existing=True)).scalar_one_or_none()
    # Another recovery worker may have terminalized the payload
    # while this transaction waited for the session-row lock.
    db.refresh(visitor_msg)
    payload = visitor_msg.response_payload or {}
    if payload.get("status") != "processing":
        db.rollback()
        return {**payload, "duplicate": True}
    mode = session.mode if session else "closed"
    superseded = mode != "agent"
    if superseded:
        reply = None
    reply_msg = add_message(db, session, "agent", reply) if reply else None
    db.flush()
    result_payload = {"reply": reply, "language": lang,
                      "lead_created": bool(lead_created) and not superseded,
                      "mode": mode,
                      "visitor_message_id": visitor_msg.id,
                      "reply_message_id": reply_msg.id if reply_msg else None,
                      "superseded": superseded}
    claimed = cast("CursorResult", db.execute(
        update(AgentMessage)
        .where(AgentMessage.id == visitor_msg.id,
               sa_cast(AgentMessage.response_payload, String)
               .like('%"status": "processing"%'))
        .values(response_payload=result_payload)))
    if claimed.rowcount != 1:
        db.rollback()
        fresh = db.get(AgentMessage, visitor_message_id)
        fresh_payload = (fresh.response_payload or {}) if fresh else {}
        if fresh_payload.get("status") != "processing":
            return {**fresh_payload, "duplicate": True}
        raise HTTPException(status_code=409,
                            detail="Message is still being processed; retry shortly.")
    db.commit()
    return result_payload

def _apply_tool_effects(db, session, outcome, lang, notify_owner) -> None:
    """Apply bounded provider-tool effects in code.

    update_lead_draft only fills the draft: the next intake question or
    the confirmation summary is appended here, and a lead is created
    only by the explicit confirmation handler. request_handoff only
    notifies the owner (throttled); it never changes session mode.
    """
    context = (outcome.prepared or {}).get("tool_context")
    effects = list(getattr(context, "effects", []) or [])
    if not effects:
        return
    state = dict(outcome.state or {})
    draft = dict(getattr(context, "draft", {}) or {})
    if draft:
        intake = dict(state.get("intake") or {})
        intake.setdefault("_intake_id", secrets.token_hex(16))
        intake.update({k: str(v)[:1000] for k, v in draft.items()})
        next_field = svc.next_intake_field(intake)
        if next_field:
            state = {"intake": intake, "intake_field": next_field}
            outcome.prepared_suffix = "\n\n" + svc.QUESTIONS[lang][next_field]
        else:
            state = {"intake": intake, "awaiting_confirmation": True}
            outcome.prepared_suffix = "\n\n" + svc.summary_text(intake, lang)
    if any(e.get("type") == "request_handoff" for e in effects):
        now = datetime.now(UTC)
        last_raw = state.get("last_handoff_notified_at")
        last = None
        if isinstance(last_raw, str):
            try:
                last = datetime.fromisoformat(last_raw)
            except ValueError:
                last = None
        if last is not None and last.tzinfo is None:
            last = last.replace(tzinfo=UTC)
        if last is None or now - last >= timedelta(minutes=10):
            reason = next(e.get("reason") for e in effects
                          if e.get("type") == "request_handoff")
            queued = notify_owner(
                db,
                "Visitor requested handoff in your profile agent chat",
                f"Session #{session.id} ({lang}), reason: {reason}. "
                "Open the admin dashboard to take over; the agent has not "
                "submitted anything or changed the session mode.")
            if queued:
                state["last_handoff_notified_at"] = now.isoformat()
    outcome.state = state


def _complete_prepared(db, session, visitor_msg, outcome, lang, notify_owner=enqueue_owner,
                       base_version=0):
    """End the DB transaction before any provider call, then reload rows."""
    session_id, visitor_message_id = session.id, visitor_msg.id
    # CAS before committing: if another worker or an owner takeover
    # advanced the session, this turn is superseded and nothing of it
    # (visitor message included) is committed; the caller retries the
    # message against fresh state. The provider has not been called yet.
    cas = cast("CursorResult", db.execute(
        update(AgentSession)
        .where(AgentSession.id == session_id,
               AgentSession.state_version == base_version,
               AgentSession.mode == "agent")
        .values(state={**outcome.state, "_v": base_version + 1},
                state_version=base_version + 1)))
    if cas.rowcount != 1:
        db.rollback()
        raise _TurnSuperseded
    session.state = {**outcome.state, "_v": base_version + 1}
    session.state_version = base_version + 1
    if visitor_msg.client_message_id:
        visitor_msg.response_payload = {
            "status": "processing",
            "started_at": datetime.now(UTC).isoformat(),
            "fallback": (outcome.prepared or {}).get("fallback"),
            "suffix": outcome.prepared_suffix,
            "state": {**outcome.state, "_v": base_version + 1},
            "language": lang,
        }
    db.commit()
    outcome.committed = True
    db.rollback()
    try:
        answer = agent_brain.complete_prepared(
            outcome.prepared, lang,
            reserve_provider_call=lambda pid=None, cap=None: _reserve_llm_call(db, pid, cap),
            record_tokens=lambda pid, tokens: __import__(
                "app.services.agent_providers", fromlist=["record_provider_tokens"]
            ).record_provider_tokens(db, pid, tokens))
    except Exception:  # noqa: BLE001 - provider failure must fall back deterministically
        answer = None
    session = db.get(AgentSession, session_id)
    visitor_msg = db.get(AgentMessage, visitor_message_id)
    if session is not None:
        db.refresh(session)
        _apply_tool_effects(db, session, outcome, lang, notify_owner)
    if not answer:
        outcome.reply = _fallback_answer(outcome.prepared, outcome.prepared_suffix, lang)
    else:
        outcome.reply = answer + outcome.prepared_suffix
    if session is not None and session.mode != "agent":
        # Owner took over (or closed) during the provider call:
        # the agent reply must not be added.
        outcome.reply = None
    return session, visitor_msg


# One in-process lock per agent session serializes turns of the same
# conversation (state transitions, intake, lead creation) so parallel
# messages cannot interleave or double-create a lead. Multi-worker
# deployments additionally get the optimistic _v state check in
# _finalize; the lock covers the single-container Compose deployment.
_SESSION_LOCKS: dict[int, threading.Lock] = {}
_SESSION_LOCKS_GUARD = threading.Lock()


def _session_lock(session_id: int) -> threading.Lock:
    with _SESSION_LOCKS_GUARD:
        if len(_SESSION_LOCKS) > 4096:
            for key in [k for k, lock in _SESSION_LOCKS.items() if not lock.locked()]:
                del _SESSION_LOCKS[key]
        return _SESSION_LOCKS.setdefault(session_id, threading.Lock())


def send_message(db: Session, command: MessageCommand, ip: str, *,
                 notify_new_visitor: Notify = enqueue_new_visitor,
                 notify_owner: Notify = enqueue_owner) -> dict:
    if not _control(db)["enabled"]:
        raise HTTPException(status_code=503, detail="Agent is disabled")
    if not (command.content or "").strip():
        raise HTTPException(status_code=422, detail="Message must not be empty")
    session = get_session(db, command.session_token, allow_closed=True)
    with _session_lock(session.id):
        db.refresh(session)
        return _send_message_locked(db, command, ip, session,
                                    notify_new_visitor, notify_owner)


def _send_message_locked(db: Session, command: MessageCommand, ip: str,
                         session: AgentSession,
                         notify_new_visitor: Notify,
                         notify_owner: Notify) -> dict:
    duplicate = _duplicate_result(db, session.id, command.client_message_id)
    if duplicate is not None and "_stale_visitor_message_id" in duplicate:
        visitor_msg = db.get(AgentMessage, duplicate["_stale_visitor_message_id"])
        payload = dict(visitor_msg.response_payload or {}) if visitor_msg else {}
        lang = payload.get("language") or session.language
        db.refresh(session)
        stale_state = payload.get("state")
        unchanged = (session.mode == "agent" and isinstance(stale_state, dict)
                     and _state_version(stale_state) == (session.state_version or 0))
        if unchanged:
            # Session never moved: complete the original turn exactly
            # as prepared (deterministic fallback, no LLM re-run).
            reply = _fallback_answer({"fallback": payload.get("fallback")},
                                     payload.get("suffix") or "", lang)
            result = _finalize(db, session, visitor_msg, reply, lang,
                               stale_state,
                               client_message_id=command.client_message_id,
                               drop_reply_if_not_agent=True,
                               expected_version=_state_version(stale_state),
                               expected_mode="agent")
            result.pop("_visitor_persisted", None)
            if not result.get("superseded"):
                return result
        # Session advanced / owner / closed: never overwrite newer
        # state with the old snapshot and never bump its version just
        # to finish this response. Deterministic fallback without the
        # possibly-stale suffix; dropped entirely outside agent mode.
        reply = _fallback_answer({"fallback": payload.get("fallback")}, "", lang)
        return _terminalize_processing(
            db, duplicate["_stale_visitor_message_id"], reply, lang)
    if duplicate is not None:
        return duplicate
    # CAS-loser retry: if another worker (or an owner takeover)
    # advanced the session mid-turn and our visitor message was not
    # committed, reprocess the same message against fresh state
    # instead of silently dropping it. Rolled-back leads/outbox rows
    # from the losing attempt cannot duplicate. If the message *was*
    # committed (provider path), the superseded result is returned
    # as-is with its real, persisted id.
    for _attempt in range(3):
        db.refresh(session)
        if session.mode == "closed":
            raise HTTPException(status_code=404, detail="Session not found")
        count = _enforce_limits(db, session, ip)
        text = command.content.strip()
        lang, visitor_msg, duplicate = _record_visitor_message(
            db, session, command, text, session.language)
        if duplicate is not None:
            if "_stale_visitor_message_id" in duplicate:
                raise HTTPException(
                    status_code=409,
                    detail="Message is still being processed; retry shortly.")
            return duplicate
        state = dict(session.state or {})
        base_version = session.state_version or 0
        base_mode = session.mode
        turn = _Turn(db=db, session=session, text=text, lang=lang, state=state,
                     intake=dict(state.get("intake") or {}),
                     visitor_count=count, visitor_message=visitor_msg,
                     notify_new_visitor=notify_new_visitor,
                     notify_owner=notify_owner)
        _notify_first_visitor(turn)
        outcome = None
        try:
            outcome = _route_turn(turn)
            expected_version = base_version
            if outcome.prepared is not None:
                session, visitor_msg = _complete_prepared(
                    db, session, visitor_msg, outcome, lang, notify_owner,
                    base_version=base_version)
                expected_version = base_version + 1
            result = _finalize(
                db, session, visitor_msg, outcome.reply, lang,
                outcome.state, lead_created=outcome.lead_created,
                client_message_id=command.client_message_id,
                drop_reply_if_not_agent=outcome.prepared is not None,
                expected_version=expected_version, expected_mode=base_mode)
        except _TurnSuperseded:
            continue
        except HTTPException:
            db.rollback()
            raise
        except Exception:
            db.rollback()
            if outcome is None or not outcome.committed:
                raise
            # The visitor message is already committed; never leave it
            # in "processing" — finalize with the deterministic fallback.
            fresh_session = db.get(AgentSession, session.id) or session
            fresh_visitor_msg = db.get(AgentMessage, visitor_msg.id) or visitor_msg
            reply = _fallback_answer(outcome.prepared,
                                     outcome.prepared_suffix, lang)
            result = _finalize(
                db, fresh_session, fresh_visitor_msg, reply, lang,
                outcome.state, client_message_id=command.client_message_id,
                drop_reply_if_not_agent=True,
                expected_version=base_version + 1, expected_mode="agent")
        persisted = result.pop("_visitor_persisted", True)
        if result.get("superseded") and not persisted:
            continue
        if result.get("superseded") and persisted and command.client_message_id:
            # Committed provider-path message whose session moved on:
            # persist its terminal outcome now instead of leaving it
            # in "processing" for a stale retry to trip over forever.
            return _terminalize_processing(
                db, result["visitor_message_id"], outcome.reply, lang,
                lead_created=outcome.lead_created)
        return result
    raise HTTPException(
        status_code=409,
        detail="Conversation changed concurrently; please retry.")
