
"""Daily retention purge, safe across multiple workers.

A singleton claim row is atomically advanced at most once per day, so only
one worker runs the purge even when several processes poll.
"""
from datetime import UTC, datetime, timedelta
from typing import cast

from sqlalchemy import CursorResult, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import (
    ActivityLog,
    AgentLead,
    AgentMessage,
    AgentSession,
    ContactMessage,
    ContentRevision,
    RetentionState,
)

CLAIM_INTERVAL = timedelta(days=1)


def claim_retention_run(db: Session, now: datetime | None = None) -> bool:
    """Atomically claim today's retention run; False if another worker has it."""
    now = now or datetime.now(UTC)
    if db.get(RetentionState, 1) is None:
        db.add(RetentionState(id=1, last_run_at=None))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
    result = cast("CursorResult", db.execute(
        update(RetentionState)
        .where(RetentionState.id == 1)
        .where((RetentionState.last_run_at.is_(None))
               | (RetentionState.last_run_at <= now - CLAIM_INTERVAL))
        .values(last_run_at=now)
    ))
    db.commit()
    return result.rowcount == 1


def run_retention(db: Session, now: datetime | None = None) -> dict[str, int]:
    now = now or datetime.now(UTC)
    counts: dict[str, int] = {}

    # Contact PII: purge by age, and soft-deleted messages sooner.
    counts["contact_messages"] = db.query(ContactMessage).filter(
        ContactMessage.created_at < now - timedelta(days=settings.contact_retention_days)
    ).delete(synchronize_session=False)
    counts["deleted_messages"] = db.query(ContactMessage).filter(
        ContactMessage.deleted_at.is_not(None),
        ContactMessage.deleted_at < now - timedelta(days=settings.deleted_message_retention_days),
    ).delete(synchronize_session=False)
    # Legacy contact-message revision snapshots must never survive.
    counts["message_revisions"] = db.query(ContentRevision).filter(
        ContentRevision.entity_type == "message"
    ).delete(synchronize_session=False)
    counts["activity_logs"] = db.query(ActivityLog).filter(
        ActivityLog.created_at < now - timedelta(days=settings.activity_retention_days)
    ).delete(synchronize_session=False)

    # Agent sessions: accepted leads survive with session_id cleared; the
    # rest of the session (messages, other leads) is purged with it.
    old_session_ids = [row[0] for row in db.query(AgentSession.id).filter(
        AgentSession.created_at < now - timedelta(days=settings.agent_retention_days)
    ).all()]
    counts["agent_sessions"] = 0
    if old_session_ids:
        db.query(AgentLead).filter(
            AgentLead.session_id.in_(old_session_ids), AgentLead.status == "accepted"
        ).update({AgentLead.session_id: None}, synchronize_session=False)
        db.query(AgentLead).filter(
            AgentLead.session_id.in_(old_session_ids)
        ).delete(synchronize_session=False)
        db.query(AgentMessage).filter(
            AgentMessage.session_id.in_(old_session_ids)
        ).delete(synchronize_session=False)
        counts["agent_sessions"] = db.query(AgentSession).filter(
            AgentSession.id.in_(old_session_ids)
        ).delete(synchronize_session=False)
    db.commit()
    return counts


def run_retention_if_due(db: Session, now: datetime | None = None) -> dict[str, int] | None:
    if not claim_retention_run(db, now=now):
        return None
    return run_retention(db, now=now)
