"""Ashby ATS API scraper."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

import httpx

from app.scrapers.base import BaseScraper

if TYPE_CHECKING:
    from app.core.config import Settings
    from app.models.company import Company

logger = logging.getLogger(__name__)


class AshbyScraper(BaseScraper):
    """Fetches jobs from Ashby job-board API for one company slug."""

    def __init__(self, company: Company, settings: Settings) -> None:
        super().__init__(company, settings)
        cfg = company.config or {}
        self._company_slug = str(cfg.get("company_slug") or "").strip()
        if not self._company_slug:
            raise ValueError("AshbyScraper requires config.company_slug")

    async def fetch_jobs(self) -> list[dict]:
        url = f"https://api.ashbyhq.com/posting-api/job-board/{self._company_slug}"
        cfg = self.company.config or {}
        include_compensation = bool(cfg.get("ashby_include_compensation", True))
        timeout = httpx.Timeout(self._settings.http_timeout_seconds)
        verify = self._settings.scrape_verify_ssl

        async def _call() -> Any:
            async with httpx.AsyncClient(
                timeout=timeout,
                follow_redirects=True,
                verify=verify,
            ) as client:
                resp = await client.get(
                    url,
                    headers=self._default_headers(),
                    params={"includeCompensation": str(include_compensation).lower()},
                )
                resp.raise_for_status()
                return resp.json()

        try:
            payload = await self._with_retries(f"Ashby list {url}", _call)
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            if status in {401, 403, 404}:
                logger.warning(
                    "Ashby inaccessible for slug=%s company_id=%s status=%s",
                    self._company_slug,
                    self.company.id,
                    status,
                )
                self.last_run_meta = {
                    "scraper_type": "ashby_api",
                    "company_slug": self._company_slug,
                    "jobs_count": 0,
                    "status_code": status,
                    "error": "board_inaccessible",
                }
                return []
            raise
        rows: list[dict] = []
        if isinstance(payload, dict):
            data = (
                payload.get("jobs")
                or payload.get("postings")
                or payload.get("results")
                or []
            )
            if isinstance(data, list):
                rows = [r for r in data if isinstance(r, dict)]

        jobs: list[dict] = []
        for row in rows:
            location = row.get("location")
            location_text = None
            if isinstance(location, dict):
                location_text = (
                    location.get("locationName")
                    or location.get("name")
                    or location.get("displayName")
                )
            elif isinstance(location, str):
                location_text = location
            jobs.append(
                {
                    "title": (row.get("title") or "").strip(),
                    "apply_url": (row.get("applyUrl") or row.get("jobUrl") or "").strip() or None,
                    "location": (location_text or "").strip() or None,
                    "raw_description": row.get("descriptionHtml") or row.get("description") or "",
                    "external_job_id": str(row.get("id") or row.get("jobId") or "") or None,
                    "source": "ashby",
                    "provider": "ashby",
                }
            )

        logger.info(
            "Fetched %s jobs from Ashby for company_id=%s slug=%s",
            len(jobs),
            self.company.id,
            self._company_slug,
        )
        self.last_run_meta = {
            "scraper_type": "ashby_api",
            "company_slug": self._company_slug,
            "jobs_count": len(jobs),
        }
        return jobs

