"""Greenhouse.io API-based scraper with enhanced logging."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, TYPE_CHECKING

import httpx

from app.scrapers.base import BaseScraper

if TYPE_CHECKING:
    from app.core.config import Settings
    from app.models.company import Company

logger = logging.getLogger(__name__)


class GreenhouseScraper(BaseScraper):
    """
    Scraper that pulls jobs from the public Greenhouse boards API.

    Expects company.config like:

        {
            "provider": "greenhouse",
            "board_token": "<company-slug>"
        }
    """

    def __init__(self, company: Company, settings: Settings) -> None:
        super().__init__(company, settings)
        cfg = company.config or {}
        self._board_token = str(cfg.get("board_token") or "").strip()
        if not self._board_token:
            raise ValueError("GreenhouseScraper requires config.board_token")

    async def fetch_jobs(self) -> list[dict]:
        base = f"https://boards-api.greenhouse.io/v1/boards/{self._board_token}"
        list_url = f"{base}/jobs"
        cfg = self.company.config or {}
        max_concurrency = max(1, int(cfg.get("detail_concurrency") or 20))

        timeout = httpx.Timeout(self._settings.http_timeout_seconds)
        verify = self._settings.scrape_verify_ssl
        limits = httpx.Limits(
            max_connections=max_concurrency + 5,
            max_keepalive_connections=max_concurrency,
        )
        semaphore = asyncio.Semaphore(max_concurrency)

        async with httpx.AsyncClient(
            timeout=timeout,
            follow_redirects=True,
            verify=verify,
            limits=limits,
        ) as client:

            async def _fetch_json(url: str) -> Any:
                resp = await client.get(url, headers=self._default_headers())
                resp.raise_for_status()
                return resp.json()

            logger.info(
                "Fetching Greenhouse job list board_token=%s company_id=%s",
                self._board_token,
                self.company.id,
            )

            async def _get_list() -> Any:
                return await _fetch_json(list_url)

            data = await self._with_retries(f"Greenhouse list {list_url}", _get_list)
            jobs = data.get("jobs") or []

            logger.info(
                "Fetched %s jobs from Greenhouse for company_id=%s board_token=%s",
                len(jobs),
                self.company.id,
                self._board_token,
            )

            # Log sample of raw API response for debugging
            if jobs:
                logger.debug(
                    "Sample raw job from API (job_id=%s): %s",
                    jobs[0].get("id"),
                    json.dumps(jobs[0], indent=2, default=str),
                )

            # Fetch details in parallel with bounded concurrency
            async def _get_detail(job: dict) -> dict | None:
                job_id = job.get("id")
                if job_id is None:
                    logger.warning(
                        "Job has no ID in list response, skipping. company_id=%s",
                        self.company.id,
                    )
                    return None
                detail_url = f"{base}/jobs/{job_id}"

                async def _detail_call() -> Any:
                    async with semaphore:
                        return await _fetch_json(detail_url)

                try:
                    detail = await self._with_retries(
                        f"Greenhouse job {job_id}", _detail_call
                    )
                except Exception as exc:  # noqa: BLE001
                    logger.warning(
                        "Failed Greenhouse job_id=%s company_id=%s: %s",
                        job_id,
                        self.company.id,
                        exc,
                    )
                    return None

                merged = {**job, **detail}
                
                # Convert to internal format
                internal_job = self._to_internal_dict(merged)
                
                # Log the transformed job data
                logger.debug(
                    "Transformed job_id=%s to internal format: %s",
                    job_id,
                    json.dumps(internal_job, indent=2, default=str),
                )
                
                logger.info(
                    "Processed Greenhouse job_id=%s company_id=%s title=%s",
                    job_id,
                    self.company.id,
                    internal_job.get("title", "NO_TITLE"),
                )
                return internal_job

            tasks = [_get_detail(j) for j in jobs]
            # Let BaseScraper retry logic handle transient failures per job.
            results = await self._gather_safe(tasks)

            cleaned: list[dict] = [r for r in results if isinstance(r, dict)]
            
            # Log summary
            logger.info(
                "Summary: Fetched %s jobs, successfully processed %s jobs, "
                "failed %s jobs. company_id=%s",
                len(jobs),
                len(cleaned),
                len(jobs) - len(cleaned),
                self.company.id,
            )
            
            # Log each job that will be inserted
            logger.info(
                "Jobs ready for DB insertion (company_id=%s):\n%s",
                self.company.id,
                json.dumps(cleaned, indent=2, default=str),
            )

            self.last_run_meta = {
                "scraper_type": "greenhouse_api",
                "board_token": self._board_token,
                "jobs_count": len(cleaned),
                "detail_concurrency": max_concurrency,
            }
            return cleaned

    async def _gather_safe(self, coros: list) -> list:
        """Run a list of coroutines and always return list of results (or None)."""

        results: list = []
        for coro in asyncio.as_completed(coros):
            try:
                res = await coro
            except Exception as exc:  # noqa: BLE001
                logger.warning("Greenhouse detail task failed: %s", exc, exc_info=True)
                res = None
            results.append(res)
        return results

    def _to_internal_dict(self, payload: dict) -> dict:
        """
        Map Greenhouse job JSON into internal raw job dict expected by JobNormalizer.
        """

        job_id = payload.get("id")
        title = (payload.get("title") or "").strip()
        absolute_url = (payload.get("absolute_url") or "").strip()

        location_name = None
        location = payload.get("location") or {}
        if isinstance(location, dict):
            location_name = (location.get("name") or "").strip() or None

        content = payload.get("content") or ""

        # Validation: Log warnings for potentially problematic data
        if not title:
            logger.warning(
                "Job job_id=%s has empty title. Raw title value: %r",
                job_id,
                payload.get("title"),
            )
        
        if not absolute_url:
            logger.warning(
                "Job job_id=%s has empty apply_url. Raw absolute_url value: %r",
                job_id,
                payload.get("absolute_url"),
            )
        
        if job_id is None:
            logger.warning("Job has no ID: %s", json.dumps(payload, default=str))
        
        internal_dict = {
            "title": title,
            "apply_url": absolute_url,
            "location": location_name,
            "raw_description": content,
            "external_job_id": str(job_id) if job_id is not None else None,
            "source": "greenhouse",
            "provider": "greenhouse",
        }
        
        # Validate required fields
        if not internal_dict.get("title"):
            logger.error(
                "VALIDATION FAILED: Job job_id=%s missing required 'title' field. "
                "This will likely fail DB insertion.",
                job_id,
            )
        
        if internal_dict.get("external_job_id") is None:
            logger.error(
                "VALIDATION FAILED: Job missing required 'external_job_id' field. "
                "This will likely fail DB insertion.",
            )

        return internal_dict
