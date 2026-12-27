"""Deletion and privacy: purge contact-message revisions, keep accepted leads.

Revision ID: 0010_deletion_privacy
Revises: 0009_reliability_abuse
"""
from alembic import op
import sqlalchemy as sa

revision = "0010_deletion_privacy"
down_revision = "0009_reliability_abuse"
branch_labels = None
depends_on = None


def _tables():
    return set(sa.inspect(op.get_bind()).get_table_names())


def upgrade():
    # Contact-message snapshots hold visitor PII and must not survive.
    op.execute(sa.text("DELETE FROM content_revisions WHERE entity_type = 'message'"))
    if "retention_state" not in _tables():
        op.create_table(
            "retention_state",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("last_run_at", sa.DateTime(timezone=True), nullable=True),
        )
    # Accepted leads outlive their agent session.
    fk_name = next((fk["name"] for fk in sa.inspect(op.get_bind()).get_foreign_keys("agent_leads")
                    if fk["constrained_columns"] == ["session_id"]), None)
    with op.batch_alter_table("agent_leads") as batch:
        batch.alter_column("session_id", existing_type=sa.Integer(), nullable=True)
        if fk_name:
            batch.drop_constraint(fk_name, type_="foreignkey")
        batch.create_foreign_key(
            "fk_agent_leads_session_id_agent_sessions", "agent_sessions",
            ["session_id"], ["id"], ondelete="SET NULL")


def downgrade():
    # Leads kept after their session purge cannot go back to NOT NULL.
    op.execute(sa.text("DELETE FROM agent_leads WHERE session_id IS NULL"))
    with op.batch_alter_table("agent_leads") as batch:
        batch.drop_constraint("fk_agent_leads_session_id_agent_sessions", type_="foreignkey")
        batch.create_foreign_key(
            "fk_agent_leads_session_id_agent_sessions", "agent_sessions",
            ["session_id"], ["id"], ondelete="CASCADE")
        batch.alter_column("session_id", existing_type=sa.Integer(), nullable=False)
    if "retention_state" in _tables():
        op.drop_table("retention_state")
    # Deleted contact-message revisions are not restored (privacy purge).
