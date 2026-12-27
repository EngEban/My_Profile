"""Owner takeover conversation state for profile agent sessions.

Revision ID: 0008_agent_conversation
Revises: 0007_profile_agent
"""
from alembic import op
import sqlalchemy as sa

revision = "0008_agent_conversation"
down_revision = "0007_profile_agent"
branch_labels = None
depends_on = None

_COLUMNS = (
    ("last_owner_notified_at", sa.DateTime(timezone=True)),
    ("owner_last_read_message_id", sa.Integer()),
    ("owner_ack_sent", sa.Boolean()),
)


def upgrade():
    bind = op.get_bind()
    existing = {c["name"] for c in sa.inspect(bind).get_columns("agent_sessions")}
    if "last_owner_notified_at" not in existing:
        op.add_column("agent_sessions",
                      sa.Column("last_owner_notified_at", sa.DateTime(timezone=True), nullable=True))
    if "owner_last_read_message_id" not in existing:
        op.add_column("agent_sessions",
                      sa.Column("owner_last_read_message_id", sa.Integer(),
                                nullable=False, server_default="0"))
    if "owner_ack_sent" not in existing:
        op.add_column("agent_sessions",
                      sa.Column("owner_ack_sent", sa.Boolean(),
                                nullable=False, server_default=sa.false()))


def downgrade():
    bind = op.get_bind()
    existing = {c["name"] for c in sa.inspect(bind).get_columns("agent_sessions")}
    for name, _ in reversed(_COLUMNS):
        if name in existing:
            op.drop_column("agent_sessions", name)
