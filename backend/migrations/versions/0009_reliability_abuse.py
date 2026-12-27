"""Reliability and abuse protection: outbox, idempotency, LLM cap, TOTP replay.

Revision ID: 0009_reliability_abuse
Revises: 0008_agent_conversation
"""
from alembic import op
import sqlalchemy as sa

revision = "0009_reliability_abuse"
down_revision = "0008_agent_conversation"
branch_labels = None
depends_on = None


def _columns(table):
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def _tables():
    return set(sa.inspect(op.get_bind()).get_table_names())


def upgrade():
    if "mfa_last_used_step" not in _columns("admin_users"):
        op.add_column("admin_users", sa.Column("mfa_last_used_step", sa.Integer(), nullable=True))
    message_columns = _columns("agent_messages")
    if "client_message_id" not in message_columns:
        op.add_column("agent_messages", sa.Column("client_message_id", sa.String(128), nullable=True))
    if "response_payload" not in message_columns:
        op.add_column("agent_messages", sa.Column("response_payload", sa.JSON(), nullable=True))
    indexes = {i["name"] for i in sa.inspect(op.get_bind()).get_indexes("agent_messages")}
    if "uq_agent_messages_session_client_id" not in indexes:
        op.create_index(
            "uq_agent_messages_session_client_id", "agent_messages",
            ["session_id", "client_message_id"], unique=True,
            sqlite_where=sa.text("client_message_id IS NOT NULL"),
            postgresql_where=sa.text("client_message_id IS NOT NULL"),
        )
    if "notification_outbox" not in _tables():
        op.create_table(
            "notification_outbox",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("kind", sa.String(40), nullable=False),
            sa.Column("recipient", sa.String(255), nullable=False),
            sa.Column("subject", sa.String(500), nullable=False),
            sa.Column("body", sa.Text(), nullable=False, server_default=""),
            sa.Column("reply_to", sa.String(255), nullable=True),
            sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
            sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("locked_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("lock_token", sa.String(64), nullable=True),
            sa.Column("last_error", sa.String(500), nullable=False, server_default=""),
            sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_notification_outbox_due", "notification_outbox",
                        ["status", "next_attempt_at"])
        op.create_index("ix_notification_outbox_status", "notification_outbox", ["status"])
    if "agent_llm_usage" not in _tables():
        op.create_table(
            "agent_llm_usage",
            sa.Column("day", sa.String(10), primary_key=True),
            sa.Column("calls", sa.Integer(), nullable=False, server_default="0"),
        )


def downgrade():
    if "agent_llm_usage" in _tables():
        op.drop_table("agent_llm_usage")
    if "notification_outbox" in _tables():
        op.drop_table("notification_outbox")
    indexes = {i["name"] for i in sa.inspect(op.get_bind()).get_indexes("agent_messages")}
    if "uq_agent_messages_session_client_id" in indexes:
        op.drop_index("uq_agent_messages_session_client_id", table_name="agent_messages")
    message_columns = _columns("agent_messages")
    if "response_payload" in message_columns:
        op.drop_column("agent_messages", "response_payload")
    if "client_message_id" in message_columns:
        op.drop_column("agent_messages", "client_message_id")
    if "mfa_last_used_step" in _columns("admin_users"):
        op.drop_column("admin_users", "mfa_last_used_step")
