"""Profile singleton guard: unique singleton_key on profiles.

The oldest profile row becomes the singleton (singleton_key=1); any
legacy duplicates keep NULL (unique constraints allow many NULLs on
both SQLite and PostgreSQL) so the migration never deletes owner data.
Application code reads the oldest row deterministically and creates
the profile race-safely against this constraint.

Revision ID: 0011_profile_singleton
Revises: 0010_deletion_privacy
"""
from alembic import op
import sqlalchemy as sa

revision = "0011_profile_singleton"
down_revision = "0010_deletion_privacy"
branch_labels = None
depends_on = None


def _columns(table):
    return {column["name"] for column in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade():
    if "singleton_key" not in _columns("profiles"):
        with op.batch_alter_table("profiles") as batch:
            batch.add_column(sa.Column("singleton_key", sa.Integer(), nullable=True))
            batch.create_unique_constraint("uq_profiles_singleton_key", ["singleton_key"])
    # Exactly one row may carry the key: the oldest profile.
    op.execute(sa.text(
        "UPDATE profiles SET singleton_key = NULL WHERE singleton_key IS NOT NULL"))
    op.execute(sa.text(
        "UPDATE profiles SET singleton_key = 1 "
        "WHERE id = (SELECT MIN(id) FROM profiles)"))
    # New rows default to the singleton key at the database level.
    with op.batch_alter_table("profiles") as batch:
        batch.alter_column("singleton_key", existing_type=sa.Integer(),
                           nullable=True, server_default="1")


def downgrade():
    if "singleton_key" in _columns("profiles"):
        with op.batch_alter_table("profiles") as batch:
            batch.drop_constraint("uq_profiles_singleton_key", type_="unique")
            batch.drop_column("singleton_key")
