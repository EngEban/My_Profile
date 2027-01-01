"""Project video embed URL and article PDF attachment.

Revision ID: 0016_video_pdf
Revises: 0015_lead_intake_key
"""
from alembic import op
import sqlalchemy as sa

revision = "0016_video_pdf"
down_revision = "0015_lead_intake_key"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("projects", sa.Column(
        "video_url", sa.String(600), nullable=False, server_default=""))
    op.add_column("articles", sa.Column(
        "pdf_media_id", sa.Integer(), nullable=True))
    with op.batch_alter_table("articles") as batch:
        batch.create_foreign_key(
            "fk_articles_pdf_media", "media_assets",
            ["pdf_media_id"], ["id"], ondelete="SET NULL")


def downgrade() -> None:
    with op.batch_alter_table("articles") as batch:
        batch.drop_constraint("fk_articles_pdf_media", type_="foreignkey")
        batch.drop_column("pdf_media_id")
    op.drop_column("projects", "video_url")
