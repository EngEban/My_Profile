
"""Durable notification outbox.

Public requests only enqueue rows in their own database transaction. A
background worker (started by the app lifespan) claims due rows atomically,
sends them via the optional SMTP settings, and retries with backoff. The
atomic claim means multiple workers cannot send the same row twice.
"""
import logging
import re
import secrets
import smtplib
import ssl
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from typing import cast

from sqlalchemy import CursorResult, or_, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import NotificationOutbox

logger = logging.getLogger(__name__)
STALE_LOCK_SECONDS = 300


def _smtp_config(db: Session | None = None) -> dict | None:
    """Resolved SMTP config: dashboard settings win, env is fallback."""
    snap = None
    try:
        from app.services.agent_control import refresh_snapshot, snapshot
        snap = refresh_snapshot(db) if db is not None else snapshot()
    except Exception:  # noqa: BLE001 - notification config must not 500
        snap = None
    notif = (snap or {}).get("notification") or {}
    # Owner saved dashboard settings: they win over env, including
    # enabled=false. No env fallback past this point.
    if notif.get("owner_configured") and not (
            notif.get("enabled") and notif.get("smtp_host")
            and notif.get("notify_email_to")):
        return None
    if notif.get("enabled") and notif.get("smtp_host") and notif.get("notify_email_to"):
        password = None
        if notif.get("smtp_password_encrypted"):
            try:
                from app.core.secrets import decrypt_secret
                password = decrypt_secret(notif["smtp_password_encrypted"])
            except Exception:  # noqa: BLE001 - send will fail visibly in outbox
                logger.warning("Stored SMTP password undecryptable")
        if (password is None and not notif.get("owner_configured")
                and settings.smtp_password
                and (settings.smtp_host or "") == notif["smtp_host"]):
            # Seeded before AGENT_SECRETS_KEY existed: env still holds it.
            password = settings.smtp_password
        return {"host": notif["smtp_host"], "port": notif["smtp_port"],
                "username": notif["smtp_username"] or None,
                "password": password,
                "from": notif["smtp_from"] or notif["smtp_username"],
                "to": notif["notify_email_to"],
                "use_tls": notif["smtp_use_tls"]}
    if settings.smtp_host:
        return {"host": settings.smtp_host, "port": settings.smtp_port,
                "username": settings.smtp_username,
                "password": settings.smtp_password,
                "from": settings.smtp_from or settings.smtp_username,
                "to": settings.notify_email_to or "",
                "use_tls": settings.smtp_use_tls}
    return None


def _configured(db: Session | None = None) -> bool:
    return _smtp_config(db) is not None


def enqueue_notification(db: Session, kind: str, subject: str, body: str,
                         reply_to: str | None = None) -> NotificationOutbox | None:
    """Queue an owner email; returns None when SMTP notification is disabled."""
    config = _smtp_config(db)
    if config is None or not config["to"]:
        return None
    row = NotificationOutbox(
        kind=kind, recipient=config["to"],
        subject=re.sub(r"[\r\n]+", " ", subject or "")[:500], body=body,
        reply_to=re.sub(r"[\r\n]+", " ", reply_to) if reply_to else reply_to,
        status="pending", attempts=0,
        next_attempt_at=datetime.now(UTC),
    )
    db.add(row)
    db.flush()
    return row


def enqueue_owner(db: Session, subject: str, body: str) -> NotificationOutbox | None:
    return enqueue_notification(db, "owner", subject, body)


def enqueue_new_contact_message(db: Session, name: str, email: str,
                                subject: str, message: str) -> NotificationOutbox | None:
    return enqueue_notification(
        db, "contact",
        f"New portfolio contact message: {subject or '(no subject)'}",
        f"From: {name} <{email}>\nSubject: {subject}\n\n{message}\n",
        reply_to=email,
    )


def _header(value: str) -> str:
    """Single-line email header value; CR/LF would break construction."""
    return re.sub(r"[\r\n]+", " ", value or "").strip()


def _send_email(recipient: str, subject: str, body: str,
                reply_to: str | None = None, config: dict | None = None,
                message_id: str | None = None) -> None:
    """Send one email. Delivery is at-least-once: if the process dies
    after the server accepts but before the outbox row is marked sent,
    the row is retried; the stable Message-ID lets receivers dedupe."""
    config = config or _smtp_config()
    if config is None:
        raise RuntimeError("SMTP is not configured")
    from app.core.netguard import resolve_validated_ips
    # Fail-closed resolve + pin: connect to a validated IP so smtplib
    # never re-resolves the hostname unchecked (DNS rebinding).
    pinned_ips = resolve_validated_ips(
        config["host"], allow_internal=settings.smtp_allow_internal_host)
    implicit_tls = config["port"] == 465
    if config["username"] and config["password"] and not (
            implicit_tls or config["use_tls"]):
        raise RuntimeError("Refusing SMTP AUTH without TLS")
    msg = EmailMessage()
    msg["Subject"] = _header(subject)
    msg["From"] = _header(config["from"] or "portfolio@localhost")
    msg["To"] = _header(recipient)
    if message_id:
        msg["Message-ID"] = _header(message_id)
    if reply_to:
        msg["Reply-To"] = _header(reply_to)
    msg.set_content(body)
    context = ssl.create_default_context()
    last_error: Exception | None = None
    for pinned_ip in pinned_ips:
        # Address failover is connection-stage only: once send_message
        # starts, the server may accept DATA before a failure surfaces,
        # so an ambiguous error propagates to the outbox (documented
        # at-least-once with a stable Message-ID) instead of resending
        # the same message through another IP in this call.
        send_started = False
        try:
            smtp: smtplib.SMTP = (
                smtplib.SMTP_SSL(timeout=10, context=context)
                if implicit_tls else smtplib.SMTP(timeout=10))
            # _host drives TLS SNI/certificate hostname verification in
            # both SMTP_SSL.connect and SMTP.starttls; the socket goes
            # to the validated IP.
            smtp._host = config["host"]  # type: ignore[attr-defined]
            with smtp as conn:
                conn.connect(pinned_ip, config["port"])
                if not implicit_tls and config["use_tls"]:
                    conn.starttls(context=context)
                if config["username"] and config["password"]:
                    conn.login(config["username"], config["password"])
                send_started = True
                conn.send_message(msg)
            return
        except (OSError, smtplib.SMTPException) as exc:
            if send_started:
                raise
            last_error = exc
    raise last_error or RuntimeError("SMTP connection failed")


def _claim(db: Session, row_id: int, now: datetime) -> str | None:
    """Atomically claim one due row; only one worker can win."""
    token = secrets.token_hex(16)
    stale_before = now - timedelta(seconds=STALE_LOCK_SECONDS)
    result = cast("CursorResult", db.execute(
        update(NotificationOutbox)
        .where(
            NotificationOutbox.id == row_id,
            NotificationOutbox.next_attempt_at <= now,
            or_(
                NotificationOutbox.status == "pending",
                (NotificationOutbox.status == "processing")
                & (NotificationOutbox.locked_at <= stale_before),
            ),
        )
        .values(status="processing", locked_at=now, lock_token=token)
    ))
    db.commit()
    return token if result.rowcount == 1 else None


def process_outbox_once(db: Session, limit: int = 10,
                        now: datetime | None = None) -> dict:
    """Send due outbox rows once. Safe to run from several workers."""
    now = now or datetime.now(UTC)
    config = _smtp_config(db)
    if config is None:
        return {"attempted": 0, "sent": 0, "failed": 0}
    stale_before = now - timedelta(seconds=STALE_LOCK_SECONDS)
    candidate_ids = [row_id for (row_id,) in (
        db.query(NotificationOutbox.id)
        .filter(
            NotificationOutbox.next_attempt_at <= now,
            or_(
                NotificationOutbox.status == "pending",
                (NotificationOutbox.status == "processing")
                & (NotificationOutbox.locked_at <= stale_before),
            ),
        )
        .order_by(NotificationOutbox.next_attempt_at.asc(), NotificationOutbox.id.asc())
        .limit(limit).all()
    )]
    db.rollback()  # end the read transaction before claiming/sending
    attempted = sent = failed = 0
    for row_id in candidate_ids:
        token = _claim(db, row_id, now)
        if not token:
            continue
        row = db.get(NotificationOutbox, row_id)
        if row is None or row.lock_token != token:
            db.rollback()
            continue
        recipient, subject, body, reply_to = row.recipient, row.subject, row.body, row.reply_to
        attempts = row.attempts + 1
        db.rollback()  # no DB transaction held during the SMTP call
        attempted += 1
        try:
            _send_email(recipient, subject, body, reply_to, config=config,
                        message_id=f"<outbox-{row_id}@portfolio>")
        except Exception as exc:  # retry with backoff, never break callers
            logger.exception("Notification outbox send failed (row %s)", row_id)
            exhausted = attempts >= settings.notification_outbox_max_attempts
            backoff = min(3600, 30 * (2 ** (attempts - 1)))
            db.execute(
                update(NotificationOutbox)
                .where(NotificationOutbox.id == row_id,
                       NotificationOutbox.lock_token == token)
                .values(
                    status="failed" if exhausted else "pending",
                    attempts=attempts,
                    next_attempt_at=now + timedelta(seconds=backoff),
                    locked_at=None, lock_token=None,
                    last_error=f"{type(exc).__name__}: {exc}"[:500],
                    body="" if exhausted else body,
                    reply_to=None if exhausted else reply_to,
                )
            )
            db.commit()
            failed += 1
        else:
            db.execute(
                update(NotificationOutbox)
                .where(NotificationOutbox.id == row_id,
                       NotificationOutbox.lock_token == token)
                .values(status="sent", attempts=attempts, sent_at=now,
                        locked_at=None, lock_token=None, last_error="",
                        body="", reply_to=None)
            )
            db.commit()
            sent += 1
    return {"attempted": attempted, "sent": sent, "failed": failed}
