"""Persist rate-limit events across API workers.

Revision ID: 0004_persistent_rate_limits
Revises: 0003_custom_pages
"""
from alembic import op
import sqlalchemy as sa

revision = "0004_persistent_rate_limits"
down_revision = "0003_custom_pages"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if "rate_limit_hits" not in sa.inspect(bind).get_table_names():
        op.create_table(
            "rate_limit_hits",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("scope", sa.String(length=80), nullable=False),
            sa.Column("key_hash", sa.String(length=64), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
    indexes = {item["name"] for item in sa.inspect(bind).get_indexes("rate_limit_hits")}
    if "ix_rate_limit_scope_key_created" not in indexes:
        op.create_index("ix_rate_limit_scope_key_created", "rate_limit_hits", ["scope", "key_hash", "created_at"], unique=False)


def downgrade():
    if "rate_limit_hits" in sa.inspect(op.get_bind()).get_table_names():
        op.drop_table("rate_limit_hits")
