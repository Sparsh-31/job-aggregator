"""Add companies.normalized_name for dedupe-safe aggregator company mapping."""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20260401_0003"
down_revision: Union[str, None] = "20260330_0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("companies", sa.Column("normalized_name", sa.String(length=255), nullable=True))
    op.execute(
        """
        UPDATE companies
        SET normalized_name = trim(
            regexp_replace(
                replace(lower(name), '&', ' and '),
                '[^a-z0-9\\s]',
                ' ',
                'g'
            )
        )
        """
    )
    op.execute(
        """
        UPDATE companies
        SET normalized_name = regexp_replace(normalized_name, '\\s+', ' ', 'g')
        """
    )
    op.create_unique_constraint(
        "uq_companies_normalized_name",
        "companies",
        ["normalized_name"],
    )


def downgrade() -> None:
    op.drop_constraint("uq_companies_normalized_name", "companies", type_="unique")
    op.drop_column("companies", "normalized_name")

