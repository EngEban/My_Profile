"""Per-intake idempotency key on agent_leads.

One session may legitimately produce several leads over time, so
there is deliberately no unique constraint on session_id alone. The
unique (session_id, intake_key) partial index makes confirming the
*same* intake idempotent (including across workers) while a new
intake in the same session creates a new lead. Legacy leads keep a
NULL key and are unaffected.

Revision ID: 0015_lead_intake_key
Revises: 0014_backfill_session_state_version
"""
from alembic import op
import sqlalchemy as sa

revision = "0015_lead_intake_key"
down_revision = "0014_backfill_session_state_version"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("agent_leads") as batch:
        batch.add_column(sa.Column("intake_key", sa.String(64), nullable=True))
    op.create_index(
        "uq_agent_leads_session_intake", "agent_leads",
        ["session_id", "intake_key"], unique=True,
        sqlite_where=sa.text("intake_key IS NOT NULL"),
        postgresql_where=sa.text("intake_key IS NOT NULL"))


def downgrade():
    op.drop_index("uq_agent_leads_session_intake", table_name="agent_leads")
    with op.batch_alter_table("agent_leads") as batch:
        batch.drop_column("intake_key")
