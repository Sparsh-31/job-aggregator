"""Expand companies.scraper_type check constraint values.

Revision ID: 20260402_0004
Revises: 20260401_0003
Create Date: 2026-04-02
"""

from alembic import op

# revision identifiers, used by Alembic.
revision = "20260402_0004"
down_revision = "20260401_0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("ck_companies_scraper_type", "companies", type_="check")
    op.create_check_constraint(
        "ck_companies_scraper_type",
        "companies",
        (
            "scraper_type IN ("
            "'api', 'html', 'playwright', 'auto', "
            "'greenhouse_api', 'lever_api', 'ashby_api', "
            "'fresherjoblist_wp'"
            ")"
        ),
    )


def downgrade() -> None:
    op.drop_constraint("ck_companies_scraper_type", "companies", type_="check")
    op.create_check_constraint(
        "ck_companies_scraper_type",
        "companies",
        "scraper_type IN ('api', 'html', 'playwright', 'auto')",
    )
