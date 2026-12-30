"""Backfill agent_sessions.state_version from legacy state["_v"].

Migration 0013 added the CAS column with default 0 but did not copy
the version existing sessions carried in their JSON state, so an
upgraded session with state["_v"] = 4 had state_version = 0 and its
next compare-and-swap failed, dropping the visitor's turn. This
revision copies the legacy value across (0013 is already merged, so
editing it would not repair databases that already applied it).
Missing/null/malformed/non-numeric values fall back to 0, which
matches a fresh session and keeps the row usable. The legacy "_v"
key is preserved; the application keeps both in sync on every write.

Revision ID: 0014_backfill_session_state_version
Revises: 0013_external_review_fixes
"""
import json

from alembic import op
import sqlalchemy as sa

revision = "0014_backfill_session_state_version"
down_revision = "0013_external_review_fixes"
branch_labels = None
depends_on = None


def _legacy_version(state) -> int:
    if isinstance(state, str):
        try:
            state = json.loads(state)
        except ValueError:
            return 0
    if not isinstance(state, dict):
        return 0
    value = state.get("_v")
    if isinstance(value, bool):
        return 0
    if isinstance(value, int):
        return value if value >= 0 else 0
    if isinstance(value, float) and value.is_integer() and value >= 0:
        return int(value)
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return 0


def upgrade():
    bind = op.get_bind()
    sessions = sa.table(
        "agent_sessions",
        sa.column("id", sa.Integer),
        sa.column("state", sa.JSON),
        sa.column("state_version", sa.Integer),
    )
    rows = bind.execute(
        sa.select(sessions.c.id, sessions.c.state)).fetchall()
    for session_id, state in rows:
        bind.execute(
            sessions.update()
            .where(sessions.c.id == session_id)
            .values(state_version=_legacy_version(state)))


def downgrade():
    # Data-only backfill: the column itself belongs to 0013. Resetting
    # to the 0013 default restores the pre-0014 contents.
    bind = op.get_bind()
    sessions = sa.table(
        "agent_sessions", sa.column("state_version", sa.Integer))
    bind.execute(sessions.update().values(state_version=0))
