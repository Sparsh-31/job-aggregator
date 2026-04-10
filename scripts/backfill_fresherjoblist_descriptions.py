"""Backfill FresherJobList job descriptions for historical rows."""

from __future__ import annotations

import argparse
import asyncio
import re

from bs4 import BeautifulSoup
from sqlalchemy import select

from app.core.database import AsyncSessionLocal
from app.models.job import Job
from app.scrapers.fresherjoblist_description_sanitizer import (
    sanitize_fresherjoblist_raw_description,
)


def _clean_html(html_or_text: str) -> str:
    if not html_or_text:
        return ""
    soup = BeautifulSoup(html_or_text, "html.parser")
    return re.sub(r"\s+", " ", soup.get_text(separator=" ")).strip()


async def run_backfill(
    telegram_channel_link: str,
    *,
    company_id_start: int,
    company_id_end: int,
    dry_run: bool,
) -> None:
    async with AsyncSessionLocal() as session:
        stmt = select(Job).where(
            Job.company_id >= company_id_start,
            Job.company_id <= company_id_end,
            Job.raw_description.is_not(None),
        )
        result = await session.execute(stmt)
        rows = list(result.scalars().all())

        scanned = 0
        updated = 0
        for row in rows:
            scanned += 1
            original_raw = row.raw_description or ""
            sanitized_raw = sanitize_fresherjoblist_raw_description(
                original_raw, telegram_channel_link
            )
            if sanitized_raw == original_raw:
                continue

            updated += 1
            if dry_run:
                continue

            row.raw_description = sanitized_raw
            row.description = _clean_html(sanitized_raw)

        if dry_run:
            await session.rollback()
        else:
            await session.commit()

    mode = "DRY-RUN" if dry_run else "COMMIT"
    print(
        f"[{mode}] scanned={scanned} updated={updated} "
        f"company_id_range={company_id_start}-{company_id_end}"
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Backfill raw_description/description for FresherJobList-derived jobs "
            "by replacing Telegram join links and removing Instagram promo blocks."
        )
    )
    parser.add_argument(
        "--telegram-link",
        required=True,
        help="Replacement Telegram link (e.g. https://t.me/bharateduhub_job)",
    )
    parser.add_argument("--company-id-start", type=int, default=45)
    parser.add_argument("--company-id-end", type=int, default=704)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Scan and report how many rows would change without committing.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    asyncio.run(
        run_backfill(
            args.telegram_link.strip(),
            company_id_start=args.company_id_start,
            company_id_end=args.company_id_end,
            dry_run=args.dry_run,
        )
    )


if __name__ == "__main__":
    main()
