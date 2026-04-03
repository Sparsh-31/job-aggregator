"""Persistence for scrape audit logs."""

from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.scrape_log import ScrapeLog


class ScrapeLogRepository:
    """Create and update scrape run records."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def start(self, company_id: int) -> ScrapeLog:
        """Create a log row at the beginning of a scrape run."""

        log = ScrapeLog(
            company_id=company_id,
            status="running",
            jobs_inserted=0,
            jobs_updated=0,
        )
        self._session.add(log)
        await self._session.flush()
        await self._session.refresh(log)
        return log

    async def finish_success(
        self,
        log: ScrapeLog,
        jobs_inserted: int,
        jobs_updated: int,
        extra: dict | None = None,
    ) -> ScrapeLog:
        """Mark a run as completed successfully."""

        log.status = "success"
        log.jobs_inserted = jobs_inserted
        log.jobs_updated = jobs_updated
        log.finished_at = datetime.now(timezone.utc)
        if extra is not None:
            log.extra = extra
        await self._session.flush()
        return log

    async def finish_failure(
        self,
        log: ScrapeLog,
        message: str,
        extra: dict | None = None,
    ) -> ScrapeLog:
        """Mark a run as failed and store the error message."""

        log.status = "failed"
        log.error_message = message[:8000] if message else None
        log.finished_at = datetime.now(timezone.utc)
        if extra is not None:
            log.extra = extra
        await self._session.flush()
        return log
