"""Agent control dashboard: settings, providers, usage, notifications.

New tables only; no existing data is touched. Singleton rows are
seeded lazily by application code from persona.json + environment so
behavior is unchanged until the owner edits them in the dashboard.
Downgrade drops the new tables (dashboard-entered provider keys and
knowledge edits are lost on downgrade; env/persona.json remain).

Revision ID: 0012_agent_control
Revises: 0011_profile_singleton
"""
from alembic import op
import sqlalchemy as sa

revision = "0012_agent_control"
down_revision = "0011_profile_singleton"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "agent_control_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("singleton_key", sa.Integer(), server_default="1", unique=True),
        sa.Column("enabled", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("knowledge", sa.JSON(), nullable=False),
        sa.Column("extra_instructions_en", sa.Text(), server_default="", nullable=False),
        sa.Column("extra_instructions_ar", sa.Text(), server_default="", nullable=False),
        sa.Column("forbidden_topics", sa.Text(), server_default="", nullable=False),
        sa.Column("max_messages_per_session", sa.Integer(), server_default="40", nullable=False),
        sa.Column("retention_days", sa.Integer(), server_default="365", nullable=False),
        sa.Column("retrieval_limit", sa.Integer(), server_default="6", nullable=False),
        sa.Column("message_ip_limit", sa.Integer(), server_default="60", nullable=False),
        sa.Column("message_ip_window_seconds", sa.Integer(), server_default="3600", nullable=False),
        sa.Column("message_session_limit", sa.Integer(), server_default="20", nullable=False),
        sa.Column("message_session_window_seconds", sa.Integer(), server_default="60", nullable=False),
        sa.Column("new_visitor_email_limit", sa.Integer(), server_default="10", nullable=False),
        sa.Column("new_visitor_email_window_seconds", sa.Integer(), server_default="3600", nullable=False),
        sa.Column("llm_temperature", sa.Float(), server_default="0.4", nullable=False),
        sa.Column("llm_max_tokens", sa.Integer(), server_default="600", nullable=False),
        sa.Column("llm_timeout_seconds", sa.Integer(), server_default="10", nullable=False),
        sa.Column("llm_max_tool_rounds", sa.Integer(), server_default="3", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "agent_providers",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("preset", sa.String(40), server_default="custom", nullable=False),
        sa.Column("base_url", sa.String(600), nullable=False),
        sa.Column("model", sa.String(200), nullable=False),
        sa.Column("api_key_encrypted", sa.Text()),
        sa.Column("priority", sa.Integer(), server_default="100", nullable=False),
        sa.Column("enabled", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("daily_cap", sa.Integer(), server_default="200", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_agent_providers_priority", "agent_providers", ["priority"])
    op.create_table(
        "agent_provider_usage",
        sa.Column("provider_id", sa.Integer(),
                  sa.ForeignKey("agent_providers.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("day", sa.String(10), primary_key=True),
        sa.Column("calls", sa.Integer(), server_default="0", nullable=False),
        sa.Column("total_tokens", sa.Integer(), server_default="0", nullable=False),
    )
    op.create_table(
        "notification_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("singleton_key", sa.Integer(), server_default="1", unique=True),
        sa.Column("enabled", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("smtp_host", sa.String(255), server_default="", nullable=False),
        sa.Column("smtp_port", sa.Integer(), server_default="587", nullable=False),
        sa.Column("smtp_username", sa.String(255), server_default="", nullable=False),
        sa.Column("smtp_password_encrypted", sa.Text()),
        sa.Column("smtp_from", sa.String(255), server_default="", nullable=False),
        sa.Column("notify_email_to", sa.String(255), server_default="", nullable=False),
        sa.Column("smtp_use_tls", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "agent_control_revisions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("section", sa.String(40), nullable=False),
        sa.Column("snapshot", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade():
    op.drop_table("agent_control_revisions")
    op.drop_table("notification_settings")
    op.drop_table("agent_provider_usage")
    op.drop_index("ix_agent_providers_priority", table_name="agent_providers")
    op.drop_table("agent_providers")
    op.drop_table("agent_control_settings")
