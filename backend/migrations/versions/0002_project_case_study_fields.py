"""Add structured project case-study fields.

Revision ID: 0002_project_case_study
Revises: 0001_initial
"""
from alembic import op
import sqlalchemy as sa

revision = "0002_project_case_study"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade():
    columns = [
        ("problem_ar", sa.Text(), ""),
        ("solution_ar", sa.Text(), ""),
        ("contribution", sa.Text(), ""),
        ("contribution_ar", sa.Text(), ""),
        ("architecture", sa.Text(), ""),
        ("architecture_ar", sa.Text(), ""),
        ("engineering_decisions", sa.Text(), ""),
        ("engineering_decisions_ar", sa.Text(), ""),
        ("challenges", sa.Text(), ""),
        ("challenges_ar", sa.Text(), ""),
        ("results", sa.Text(), ""),
        ("results_ar", sa.Text(), ""),
        ("documentation_url", sa.String(length=600), ""),
    ]
    # 0001_initial builds metadata from the current models. On a fresh database,
    # these columns may already exist; older databases still receive them here.
    existing = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("projects")}
    for name, column_type, default in columns:
        if name not in existing:
            # Keep the empty-string server default for cross-database compatibility
            # (SQLite cannot ALTER COLUMN DROP DEFAULT in-place).
            op.add_column("projects", sa.Column(name, column_type, nullable=False, server_default=default))


def downgrade():
    existing = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("projects")}
    for name in (
        "documentation_url", "results_ar", "results", "challenges_ar", "challenges",
        "engineering_decisions_ar", "engineering_decisions", "architecture_ar",
        "architecture", "contribution_ar", "contribution", "solution_ar", "problem_ar",
    ):
        if name in existing:
            op.drop_column("projects", name)
