"""FastAPI application entrypoint."""

from __future__ import annotations

import asyncio
import logging
import sys
from contextlib import asynccontextmanager

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from fastapi import FastAPI

from app.api.routers import admin, companies, jobs
from app.core.config import get_settings
from app.scheduler.jobs import run_daily_scrape, run_fresherjoblist_scrape

if sys.platform.startswith("win"):
    asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    scheduler = AsyncIOScheduler()
    scheduler.add_job(
        run_daily_scrape,
        CronTrigger(
            hour=settings.scrape_cron_hour,
            minute=settings.scrape_cron_minute,
        ),
        id="daily_scrape",
        replace_existing=True,
    )
    scheduler.add_job(
        run_fresherjoblist_scrape,
        CronTrigger(
            hour=settings.fresherjoblist_cron_hour,
            minute=settings.fresherjoblist_cron_minute,
        ),
        id="fresherjoblist_scrape",
        replace_existing=True,
    )
    scheduler.start()
    logger.info(
        "Scheduler started: daily scrape at %02d:%02d",
        settings.scrape_cron_hour,
        settings.scrape_cron_minute,
    )
    logger.info(
        "Scheduler started: FresherJobList cron at %02d:%02d (server local time) company_id=%s",
        settings.fresherjoblist_cron_hour,
        settings.fresherjoblist_cron_minute,
        settings.fresherjoblist_company_id,
    )
    yield
    scheduler.shutdown(wait=False)
    logger.info("Scheduler stopped")


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        lifespan=lifespan,
    )
    app.include_router(jobs.router)
    app.include_router(companies.router)
    app.include_router(admin.router)

    @app.get("/health", tags=["health"])
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
