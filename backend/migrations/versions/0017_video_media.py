"""Project uploaded video media.

Revision ID: 0017_video_media
Revises: 0016_video_pdf
"""
import sqlalchemy as sa
from alembic import op

revision = "0017_video_media"
down_revision = "0016_video_pdf"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("projects") as batch:
        batch.add_column(sa.Column("video_media_id", sa.Integer(), nullable=True))
        batch.create_foreign_key(
            "fk_projects_video_media_id", "media_assets", ["video_media_id"], ["id"],
            ondelete="SET NULL")


def downgrade() -> None:
    with op.batch_alter_table("projects") as batch:
        batch.drop_constraint("fk_projects_video_media_id", type_="foreignkey")
        batch.drop_column("video_media_id")
