"""Profile agent sessions, messages and classified leads.

Revision ID: 0007_profile_agent
Revises: 0006_soft_delete_mfa
"""
from alembic import op
import sqlalchemy as sa

revision = "0007_profile_agent"
down_revision = "0006_soft_delete_mfa"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if "agent_sessions" not in tables:
        op.create_table(
            "agent_sessions",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
            sa.Column("language", sa.String(5), nullable=False, server_default="ar"),
            sa.Column("mode", sa.String(20), nullable=False, server_default="agent"),
            sa.Column("state", sa.JSON(), nullable=False, server_default="{}"),
            sa.Column("notified_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("ip_hash", sa.String(64), nullable=False, server_default=""),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_agent_sessions_token_hash", "agent_sessions", ["token_hash"])
        op.create_index("ix_agent_sessions_mode", "agent_sessions", ["mode"])
    if "agent_messages" not in tables:
        op.create_table(
            "agent_messages",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("session_id", sa.Integer(), sa.ForeignKey("agent_sessions.id", ondelete="CASCADE"), nullable=False),
            sa.Column("role", sa.String(20), nullable=False),
            sa.Column("content", sa.Text(), nullable=False),
            sa.Column("channel", sa.String(10), nullable=False, server_default="text"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_agent_messages_session_id", "agent_messages", ["session_id"])
        op.create_index("ix_agent_messages_session_created", "agent_messages", ["session_id", "created_at"])
    if "agent_leads" not in tables:
        op.create_table(
            "agent_leads",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("session_id", sa.Integer(), sa.ForeignKey("agent_sessions.id", ondelete="CASCADE"), nullable=False),
            sa.Column("name", sa.String(160), nullable=False, server_default=""),
            sa.Column("contact", sa.String(255), nullable=False, server_default=""),
            sa.Column("request_type", sa.String(160), nullable=False, server_default=""),
            sa.Column("description", sa.Text(), nullable=False, server_default=""),
            sa.Column("timeline", sa.String(255), nullable=False, server_default=""),
            sa.Column("summary", sa.Text(), nullable=False, server_default=""),
            sa.Column("priority", sa.String(20), nullable=False, server_default="normal"),
            sa.Column("fit", sa.String(20), nullable=False, server_default="review"),
            sa.Column("seriousness", sa.String(20), nullable=False, server_default="partial"),
            sa.Column("status", sa.String(30), nullable=False, server_default="new"),
            sa.Column("draft_reply", sa.Text(), nullable=False, server_default=""),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_agent_leads_session_id", "agent_leads", ["session_id"])
        op.create_index("ix_agent_leads_priority", "agent_leads", ["priority"])
        op.create_index("ix_agent_leads_status", "agent_leads", ["status"])


def downgrade():
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    for table in ("agent_leads", "agent_messages", "agent_sessions"):
        if table in tables:
            op.drop_table(table)
