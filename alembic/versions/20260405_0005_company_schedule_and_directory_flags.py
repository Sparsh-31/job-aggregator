"""Add schedule_scrape and visible_in_directory to companies.

Revision ID: 20260405_0005
Revises: 20260402_0004
Create Date: 2026-04-05
"""

from alembic import op
import sqlalchemy as sa

revision = "20260405_0005"
down_revision = "20260402_0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "companies",
        sa.Column(
            "schedule_scrape",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
    )
    op.add_column(
        "companies",
        sa.Column(
            "visible_in_directory",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
    )
    op.alter_column("companies", "schedule_scrape", server_default=None)
    op.alter_column("companies", "visible_in_directory", server_default=None)


def downgrade() -> None:
    op.drop_column("companies", "visible_in_directory")
    op.drop_column("companies", "schedule_scrape")
