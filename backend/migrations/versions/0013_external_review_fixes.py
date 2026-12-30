"""External-review fixes: owner-configured flag, session CAS version,
dashboard authority + session CAS.

notification_settings.owner_configured distinguishes "seeded from env"
from "owner saved in dashboard" so disabling SMTP in the dashboard
really disables it. agent_sessions.state_version backs a real
compare-and-swap in SQL for multi-worker deployments (duplicate-lead
prevention lives in the CAS + existing-lead check, not a unique
index: one session may legitimately produce leads over time).

Revision ID: 0013_external_review_fixes
Revises: 0012_agent_control
"""
from alembic import op
import sqlalchemy as sa

revision = "0013_external_review_fixes"
down_revision = "0012_agent_control"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("notification_settings") as batch:
        batch.add_column(sa.Column(
            "owner_configured", sa.Boolean(),
            server_default=sa.false(), nullable=False))
    with op.batch_alter_table("agent_sessions") as batch:
        batch.add_column(sa.Column(
            "state_version", sa.Integer(),
            server_default="0", nullable=False))


def downgrade():
    with op.batch_alter_table("agent_sessions") as batch:
        batch.drop_column("state_version")
    with op.batch_alter_table("notification_settings") as batch:
        batch.drop_column("owner_configured")
