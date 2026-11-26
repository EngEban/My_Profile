"""Add Arabic translations for supporting profile content.

Revision ID: 0005_bilingual_support
Revises: 0004_persistent_rate_limits
"""
from alembic import op
import sqlalchemy as sa

revision = "0005_bilingual_support"
down_revision = "0004_persistent_rate_limits"
branch_labels = None
depends_on = None

COLUMNS = {
    "profiles": [
        ("professional_summary_ar", sa.Text()),
        ("location_ar", sa.String(length=180)),
    ],
    "research_items": [
        ("methodology_ar", sa.Text()),
        ("findings_ar", sa.Text()),
    ],
    "skills": [
        ("description_ar", sa.String(length=500)),
    ],
    "experiences": [
        ("organization_ar", sa.String(length=180)),
        ("location_ar", sa.String(length=180)),
    ],
    "education": [
        ("institution_ar", sa.String(length=180)),
        ("field_of_study_ar", sa.String(length=180)),
        ("description_ar", sa.Text()),
    ],
    "certifications": [
        ("name_ar", sa.String(length=200)),
        ("issuer_ar", sa.String(length=180)),
        ("description_ar", sa.Text()),
    ],
}


def upgrade():
    bind = op.get_bind()
    table_names = set(sa.inspect(bind).get_table_names())
    for table_name, columns in COLUMNS.items():
        if table_name not in table_names:
            continue
        existing = {column["name"] for column in sa.inspect(bind).get_columns(table_name)}
        for column_name, column_type in columns:
            if column_name not in existing:
                # Keep the server default for compatibility with existing rows
                # and with SQLite, which cannot drop a column default in-place.
                op.add_column(
                    table_name,
                    sa.Column(column_name, column_type, nullable=False, server_default=""),
                )


def downgrade():
    bind = op.get_bind()
    table_names = set(sa.inspect(bind).get_table_names())
    for table_name, columns in reversed(list(COLUMNS.items())):
        if table_name not in table_names:
            continue
        existing = {column["name"] for column in sa.inspect(bind).get_columns(table_name)}
        for column_name, _ in reversed(columns):
            if column_name in existing:
                op.drop_column(table_name, column_name)
