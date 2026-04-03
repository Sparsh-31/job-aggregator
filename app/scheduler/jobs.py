"""Cron-triggered scrape jobs."""

import logging

from app.core.config import get_settings
from app.core.database import AsyncSessionLocal
from app.services.scraper_service import ScraperService

logger = logging.getLogger(__name__)


async def run_daily_scrape() -> None:
    """
    Entry point for the scheduler: scrape all active companies and commit once.
    """

    async with AsyncSessionLocal() as session:
        try:
            service = ScraperService(session)
            summary = await service.scrape_all_active()
            await session.commit()
            logger.info("Daily scrape completed: %s", summary)
        except Exception:
            await session.rollback()
            logger.exception("Daily scrape failed")
            raise


async def run_fresherjoblist_scrape() -> None:
    """
    Run scrape for one configured FresherJobList source company.
    """

    settings = get_settings()
    company_id = settings.fresherjoblist_company_id
    if company_id is None:
        logger.warning(
            "FresherJobList scheduled scrape skipped: FRESHERJOBLIST_COMPANY_ID not set"
        )
        return

    async with AsyncSessionLocal() as session:
        try:
            service = ScraperService(session)
            summary = await service.scrape_company(company_id=company_id)
            await session.commit()
            logger.info(
                "FresherJobList scheduled scrape completed company_id=%s summary=%s",
                company_id,
                summary,
            )
        except Exception:
            await session.rollback()
            logger.exception(
                "FresherJobList scheduled scrape failed company_id=%s",
                company_id,
            )
            raise
