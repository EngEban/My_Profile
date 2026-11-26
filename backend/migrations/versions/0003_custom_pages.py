"""Add dynamic CMS pages.

Revision ID: 0003_custom_pages
Revises: 0002_project_case_study
"""
from alembic import op
import sqlalchemy as sa

revision = "0003_custom_pages"
down_revision = "0002_project_case_study"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "custom_pages" not in inspector.get_table_names():
        op.create_table(
            "custom_pages",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("slug", sa.String(length=220), nullable=False),
            sa.Column("title", sa.String(length=220), nullable=False),
            sa.Column("title_ar", sa.String(length=220), nullable=False, server_default=""),
            sa.Column("excerpt", sa.String(length=600), nullable=False, server_default=""),
            sa.Column("excerpt_ar", sa.String(length=600), nullable=False, server_default=""),
            sa.Column("blocks", sa.JSON(), nullable=False, server_default="[]"),
            sa.Column("status", sa.String(length=20), nullable=False, server_default="draft"),
            sa.Column("show_in_navigation", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("navigation_label", sa.String(length=120), nullable=False, server_default=""),
            sa.Column("navigation_label_ar", sa.String(length=120), nullable=False, server_default=""),
            sa.Column("navigation_order", sa.Integer(), nullable=False, server_default="100"),
            sa.Column("seo_title", sa.String(length=255), nullable=False, server_default=""),
            sa.Column("seo_description", sa.String(length=500), nullable=False, server_default=""),
            sa.Column("social_image_media_id", sa.Integer(), sa.ForeignKey("media_assets.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("slug", name="uq_custom_pages_slug"),
        )
    inspector = sa.inspect(bind)
    indexes = {item["name"] for item in inspector.get_indexes("custom_pages")}
    if "ix_custom_pages_slug" not in indexes:
        op.create_index("ix_custom_pages_slug", "custom_pages", ["slug"], unique=True)
    if "ix_custom_pages_status" not in indexes:
        op.create_index("ix_custom_pages_status", "custom_pages", ["status"], unique=False)
    if "ix_custom_pages_status_navigation" not in indexes:
        op.create_index("ix_custom_pages_status_navigation", "custom_pages", ["status", "show_in_navigation", "navigation_order"], unique=False)


def downgrade():
    bind = op.get_bind()
    if "custom_pages" in sa.inspect(bind).get_table_names():
        op.drop_table("custom_pages")
