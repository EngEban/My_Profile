
"""Daily retention purge, safe across multiple workers.

A singleton claim row is atomically advanced at most once per day, so only
one worker runs the purge even when several processes poll. The claim is
rolled back if the purge fails, so a failed run is retried on the next
poll instead of being skipped for a whole day.
"""
from datetime import UTC, datetime, timedelta
from typing import cast

from sqlalchemy import CursorResult, func, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import (
    ActivityLog,
    AgentControlRevision,
    AgentLead,
    AgentLlmUsage,
    AgentMessage,
    AgentProviderUsage,
    AgentSession,
    ContactMessage,
    ContentRevision,
    NotificationOutbox,
    RateLimitHit,
    RetentionState,
)

CLAIM_INTERVAL = timedelta(days=1)


def _claim(db: Session, now: datetime) -> tuple[bool, datetime | None]:
    """Atomically claim today's run; returns (claimed, previous_last_run)."""
    state = db.get(RetentionState, 1)
    if state is None:
        db.add(RetentionState(id=1, last_run_at=None))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
        state = db.get(RetentionState, 1)
    previous = state.last_run_at if state is not None else None
    result = cast("CursorResult", db.execute(
        update(RetentionState)
        .where(RetentionState.id == 1)
        .where((RetentionState.last_run_at.is_(None))
               | (RetentionState.last_run_at <= now - CLAIM_INTERVAL))
        .values(last_run_at=now)
        # No session sync: SQLite returns naive datetimes and the ORM
        # evaluator would compare them against the aware cutoff.
        .execution_options(synchronize_session=False)
    ))
    db.commit()
    return result.rowcount == 1, previous


def claim_retention_run(db: Session, now: datetime | None = None) -> bool:
    """Atomically claim today's retention run; False if another worker has it."""
    claimed, _previous = _claim(db, now or datetime.now(UTC))
    return claimed


def _purge_content_revisions(db: Session, now: datetime) -> int:
    """Age out old snapshots and cap history per entity.

    The newest revision of each entity always survives the age purge so
    restore stays possible; the per-entity cap keeps the newest N.
    """
    deleted = 0
    newest_ids = (db.query(func.max(ContentRevision.id))
                  .group_by(ContentRevision.entity_type, ContentRevision.entity_id))
    deleted += db.query(ContentRevision).filter(
        ContentRevision.created_at < now - timedelta(
            days=settings.content_revision_retention_days),
        ContentRevision.id.notin_(newest_ids),
    ).delete(synchronize_session=False)
    cap = settings.content_revision_max_per_entity
    over_cap = (db.query(ContentRevision.entity_type, ContentRevision.entity_id,
                         func.count(ContentRevision.id))
                .group_by(ContentRevision.entity_type, ContentRevision.entity_id)
                .having(func.count(ContentRevision.id) > cap).all())
    for entity_type, entity_id, _count in over_cap:
        stale_ids = [row[0] for row in db.query(ContentRevision.id).filter(
            ContentRevision.entity_type == entity_type,
            ContentRevision.entity_id == entity_id,
        ).order_by(ContentRevision.created_at.desc(), ContentRevision.id.desc())
            .offset(cap).all()]
        if stale_ids:
            deleted += db.query(ContentRevision).filter(
                ContentRevision.id.in_(stale_ids)).delete(synchronize_session=False)
    return deleted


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

    # Operational rows: rate-limit hits only matter inside their window,
    # delivered/exhausted outbox rows are delivery receipts, and the LLM
    # usage ledger only feeds today's cap.
    counts["rate_limit_hits"] = db.query(RateLimitHit).filter(
        RateLimitHit.created_at < now - timedelta(days=settings.rate_limit_retention_days)
    ).delete(synchronize_session=False)
    outbox_cutoff = now - timedelta(days=settings.outbox_retention_days)
    counts["notification_outbox"] = db.query(NotificationOutbox).filter(
        NotificationOutbox.status.in_(("sent", "failed")),
        func.coalesce(NotificationOutbox.sent_at, NotificationOutbox.updated_at) < outbox_cutoff,
    ).delete(synchronize_session=False)
    counts["content_revisions"] = _purge_content_revisions(db, now)
    usage_cutoff_day = (now - timedelta(
        days=settings.agent_llm_usage_retention_days)).date().isoformat()
    counts["agent_llm_usage"] = db.query(AgentLlmUsage).filter(
        AgentLlmUsage.day < usage_cutoff_day
    ).delete(synchronize_session=False)
    counts["agent_provider_usage"] = db.query(AgentProviderUsage).filter(
        AgentProviderUsage.day < usage_cutoff_day
    ).delete(synchronize_session=False)
    counts["agent_control_revisions"] = db.query(AgentControlRevision).filter(
        AgentControlRevision.created_at < now - timedelta(
            days=settings.agent_control_revision_retention_days)
    ).delete(synchronize_session=False)
    # Pending notifications must not hold visitor text forever when
    # SMTP is unconfigured: expire + scrub after the max pending age.
    pending_cutoff = now - timedelta(
        days=settings.notification_outbox_pending_max_days)
    counts["notification_outbox_expired"] = cast("CursorResult", db.execute(
        update(NotificationOutbox)
        .where(NotificationOutbox.status.in_(("pending", "processing")),
               NotificationOutbox.created_at < pending_cutoff)
        .values(status="failed", body="", reply_to=None, locked_at=None,
                lock_token=None,
                last_error="expired: pending beyond retention limit")
        .execution_options(synchronize_session=False))).rowcount or 0

    # Accepted leads are owner business records: kept indefinitely by
    # default (accepted_lead_retention_days=0) unless the owner opts in.
    counts["accepted_leads"] = 0
    if settings.accepted_lead_retention_days > 0:
        counts["accepted_leads"] = db.query(AgentLead).filter(
            AgentLead.status == "accepted",
            AgentLead.updated_at < now - timedelta(
                days=settings.accepted_lead_retention_days),
        ).delete(synchronize_session=False)

    # Agent sessions purge by last activity (newest message or session
    # update), not creation: a long-lived conversation stays while it is
    # active. Accepted leads survive with session_id cleared; the rest
    # of the session (messages, other leads) is purged with it.
    from app.services.agent_control import refresh_snapshot
    retention_days = refresh_snapshot(db)["retention_days"]
    session_cutoff = now - timedelta(days=retention_days)
    active_session_ids = db.query(AgentMessage.session_id).filter(
        AgentMessage.created_at >= session_cutoff)
    old_session_ids = [row[0] for row in db.query(AgentSession.id).filter(
        AgentSession.updated_at < session_cutoff,
        AgentSession.id.notin_(active_session_ids),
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
    now = now or datetime.now(UTC)
    claimed, previous = _claim(db, now)
    if not claimed:
        return None
    try:
        return run_retention(db, now=now)
    except Exception:
        # The daily claim must not advance past a failed purge: restore
        # the previous claim value (only if nobody else advanced it) so
        # the next poll retries instead of skipping a day.
        db.rollback()
        db.execute(
            update(RetentionState)
            .where(RetentionState.id == 1, RetentionState.last_run_at == now)
            .values(last_run_at=previous)
            .execution_options(synchronize_session=False))
        db.commit()
        raise
