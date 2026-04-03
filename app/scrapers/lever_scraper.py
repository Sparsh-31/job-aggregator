"""Lever ATS API scraper."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

import httpx

from app.scrapers.base import BaseScraper

if TYPE_CHECKING:
    from app.core.config import Settings
    from app.models.company import Company

logger = logging.getLogger(__name__)


class LeverScraper(BaseScraper):
    """Fetches jobs from Lever postings API for one company slug."""

    def __init__(self, company: Company, settings: Settings) -> None:
        super().__init__(company, settings)
        cfg = company.config or {}
        self._company_slug = str(cfg.get("company_slug") or "").strip()
        if not self._company_slug:
            raise ValueError("LeverScraper requires config.company_slug")

    async def fetch_jobs(self) -> list[dict]:
        url = f"https://api.lever.co/v0/postings/{self._company_slug}?mode=json"
        timeout = httpx.Timeout(self._settings.http_timeout_seconds)
        verify = self._settings.scrape_verify_ssl

        async def _call() -> Any:
            async with httpx.AsyncClient(
                timeout=timeout,
                follow_redirects=True,
                verify=verify,
            ) as client:
                resp = await client.get(url, headers=self._default_headers())
                resp.raise_for_status()
                return resp.json()

        try:
            payload = await self._with_retries(f"Lever list {url}", _call)
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            if status in {404, 410}:
                logger.warning(
                    "Lever invalid company_slug or no jobs slug=%s company_id=%s status=%s",
                    self._company_slug,
                    self.company.id,
                    status,
                )
                self.last_run_meta = {
                    "scraper_type": "lever_api",
                    "company_slug": self._company_slug,
                    "jobs_count": 0,
                    "status_code": status,
                    "error": "invalid_company_slug_or_no_jobs",
                }
                return []
            raise
        rows = payload if isinstance(payload, list) else []
        jobs: list[dict] = []

        for row in rows:
            if not isinstance(row, dict):
                continue
            categories = row.get("categories") or {}
            location = None
            if isinstance(categories, dict):
                location = (categories.get("location") or "").strip() or None
            jobs.append(
                {
                    "title": (row.get("text") or "").strip(),
                    "apply_url": (row.get("hostedUrl") or "").strip() or None,
                    "location": location,
                    "raw_description": row.get("description") or "",
                    "external_job_id": str(row.get("id") or "") or None,
                    "source": "lever",
                    "provider": "lever",
                }
            )

        if not jobs:
            logger.info(
                "Lever invalid company_slug or no jobs slug=%s company_id=%s",
                self._company_slug,
                self.company.id,
            )
        else:
            logger.info(
                "Fetched %s jobs from Lever for company_id=%s slug=%s",
                len(jobs),
                self.company.id,
                self._company_slug,
            )
        self.last_run_meta = {
            "scraper_type": "lever_api",
            "company_slug": self._company_slug,
            "jobs_count": len(jobs),
        }
        return jobs

