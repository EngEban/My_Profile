"""Soft delete, content revisions, MFA fields and media variants.

Revision ID: 0006_soft_delete_mfa
Revises: 0005_bilingual_support
"""
from alembic import op
import sqlalchemy as sa

revision = "0006_soft_delete_mfa"
down_revision = "0005_bilingual_support"
branch_labels = None
depends_on = None

SOFT_DELETE_TABLES = ["projects", "research_items", "articles", "skills", "experiences",
                      "education", "certifications", "contact_messages", "custom_pages"]


def _columns(bind, table):
    return {c["name"] for c in sa.inspect(bind).get_columns(table)}


def upgrade():
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    for table in SOFT_DELETE_TABLES:
        if table in tables and "deleted_at" not in _columns(bind, table):
            op.add_column(table, sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True))
            op.create_index(f"ix_{table}_deleted_at", table, ["deleted_at"])
    if "admin_users" in tables:
        cols = _columns(bind, "admin_users")
        if "mfa_secret_encrypted" not in cols:
            op.add_column("admin_users", sa.Column("mfa_secret_encrypted", sa.String(500), nullable=True))
        if "mfa_enabled" not in cols:
            op.add_column("admin_users", sa.Column("mfa_enabled", sa.Boolean(), nullable=False, server_default=sa.false()))
    if "media_assets" in tables:
        cols = _columns(bind, "media_assets")
        for name, type_ in (("width", sa.Integer()), ("height", sa.Integer())):
            if name not in cols:
                op.add_column("media_assets", sa.Column(name, type_, nullable=True))
        if "variants" not in cols:
            op.add_column("media_assets", sa.Column("variants", sa.JSON(), nullable=False, server_default="[]"))
    if "content_revisions" not in tables:
        op.create_table(
            "content_revisions",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("entity_type", sa.String(80), nullable=False),
            sa.Column("entity_id", sa.Integer(), nullable=False),
            sa.Column("action", sa.String(40), nullable=False),
            sa.Column("snapshot", sa.JSON(), nullable=False, server_default="{}"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_content_revisions_entity", "content_revisions",
                        ["entity_type", "entity_id", "created_at"])


def downgrade():
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if "content_revisions" in tables:
        op.drop_index("ix_content_revisions_entity", table_name="content_revisions")
        op.drop_table("content_revisions")
    for table, cols in (("media_assets", ["variants", "height", "width"]),
                        ("admin_users", ["mfa_enabled", "mfa_secret_encrypted"])):
        if table in tables:
            existing = _columns(bind, table)
            for col in cols:
                if col in existing:
                    op.drop_column(table, col)
    for table in reversed(SOFT_DELETE_TABLES):
        if table in tables and "deleted_at" in _columns(bind, table):
            op.drop_index(f"ix_{table}_deleted_at", table_name=table)
            op.drop_column(table, "deleted_at")
