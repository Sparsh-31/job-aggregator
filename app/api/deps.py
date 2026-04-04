"""FastAPI dependencies for sessions and services."""

from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.database import get_db_session
from app.services.aggregator_service import AggregatorService
from app.services.company_service import CompanyService
from app.services.job_service import JobService
from app.services.scraper_service import ScraperService
from app.services.telegram_notification_service import TelegramNotificationService

SessionDep = Annotated[AsyncSession, Depends(get_db_session)]


def get_app_settings() -> Settings:
    return get_settings()


SettingsDep = Annotated[Settings, Depends(get_app_settings)]


def get_job_service(session: SessionDep) -> JobService:
    return JobService(session)


JobServiceDep = Annotated[JobService, Depends(get_job_service)]


def get_company_service(session: SessionDep) -> CompanyService:
    return CompanyService(session)


CompanyServiceDep = Annotated[CompanyService, Depends(get_company_service)]


def get_scraper_service(
    session: SessionDep,
    settings: SettingsDep,
) -> ScraperService:
    return ScraperService(session, settings)


ScraperServiceDep = Annotated[ScraperService, Depends(get_scraper_service)]


def get_aggregator_service(
    session: SessionDep,
    settings: SettingsDep,
) -> AggregatorService:
    return AggregatorService(session, settings)


AggregatorServiceDep = Annotated[AggregatorService, Depends(get_aggregator_service)]


def get_telegram_notification_service(
    session: SessionDep,
    settings: SettingsDep,
) -> TelegramNotificationService:
    return TelegramNotificationService(session, settings)


TelegramNotificationServiceDep = Annotated[
    TelegramNotificationService, Depends(get_telegram_notification_service)
]
