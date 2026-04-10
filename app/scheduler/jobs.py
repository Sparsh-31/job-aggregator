"""Cron-triggered scrape jobs."""

import logging

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.database import AsyncSessionLocal
from app.services.scraper_service import ScraperService
from app.services.telegram_notification_service import TelegramNotificationService

logger = logging.getLogger(__name__)


async def _send_fresherjoblist_telegram_if_configured(
    session: AsyncSession, settings: Settings
) -> None:
    """Uses TelegramNotificationService.send_latest_jobs_alert (same as admin route, no HTTP)."""
    token = (settings.telegram_bot_token or "").strip()
    raw_chat_ids = (settings.telegram_chat_ids or "").strip()
    if not token or not raw_chat_ids:
        logger.info(
            "FresherJobList cron: Telegram step skipped (TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_IDS missing)"
        )
        return
    logger.info("FresherJobList cron: Telegram step started (in-process send_latest_jobs_alert)")
    try:
        notifier = TelegramNotificationService(session, settings)
        result = await notifier.send_latest_jobs_alert()
        logger.info("FresherJobList cron: Telegram step completed ok %s", result)
    except Exception as exc:
        logger.exception(
            "FresherJobList cron: Telegram step failed (scrape already committed): %s",
            exc,
        )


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
    Run scrape for one configured FresherJobList source company, then Telegram if configured.

    Telegram uses the same service method as ``POST /admin/notifications/telegram/run``;
    nothing calls the HTTP API from here.
    """

    settings = get_settings()
    company_id = settings.fresherjoblist_company_id
    if company_id is None:
        logger.warning(
            "FresherJobList cron job skipped: FRESHERJOBLIST_COMPANY_ID not set"
        )
        return

    schedule_desc = (
        f"daily at {settings.fresherjoblist_cron_hour:02d}:"
        f"{settings.fresherjoblist_cron_minute:02d} server local time"
    )

    logger.info(
        "FresherJobList cron job started company_id=%s schedule=%s",
        company_id,
        schedule_desc,
    )

    async with AsyncSessionLocal() as session:
        try:
            service = ScraperService(session)
            summary = await service.scrape_company(company_id=company_id)
            await session.commit()
            logger.info(
                "FresherJobList cron job: scrape committed company_id=%s summary=%s",
                company_id,
                summary,
            )
            await _send_fresherjoblist_telegram_if_configured(session, settings)
            logger.info(
                "FresherJobList cron job completed successfully company_id=%s",
                company_id,
            )
        except Exception as exc:
            await session.rollback()
            logger.exception(
                "FresherJobList cron job failed company_id=%s: %s",
                company_id,
                exc,
            )
            raise
