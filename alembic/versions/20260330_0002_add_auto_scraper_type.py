"""Allow companies.scraper_type = auto."""

from typing import Sequence, Union

from alembic import op

revision: str = "20260330_0002"
down_revision: Union[str, None] = "20260328_0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_constraint("ck_companies_scraper_type", "companies", type_="check")
    op.create_check_constraint(
        "ck_companies_scraper_type",
        "companies",
        "scraper_type IN ('api', 'html', 'playwright', 'auto')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_companies_scraper_type", "companies", type_="check")
    op.create_check_constraint(
        "ck_companies_scraper_type",
        "companies",
        "scraper_type IN ('api', 'html', 'playwright')",
    )

