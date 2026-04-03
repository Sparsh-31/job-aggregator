"""Adzuna provider client."""

from __future__ import annotations

from typing import Any

import httpx

from app.core.config import Settings


class AdzunaProvider:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def fetch_jobs(
        self,
        *,
        country: str = "in",
        page: int = 1,
        results_per_page: int = 20,
        what: str = "software developer",
        where: str = "india",
    ) -> list[dict]:
        if not self._settings.adzuna_app_id or not self._settings.adzuna_app_key:
            return []

        url = f"https://api.adzuna.com/v1/api/jobs/{country}/search/{page}"
        params = {
            "app_id": self._settings.adzuna_app_id,
            "app_key": self._settings.adzuna_app_key,
            "results_per_page": results_per_page,
            "what": what,
            "where": where,
        }
        timeout = httpx.Timeout(self._settings.http_timeout_seconds)
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            resp = await client.get(url, params=params)
            resp.raise_for_status()
            payload: Any = resp.json()

        rows = payload.get("results") if isinstance(payload, dict) else []
        jobs: list[dict] = []
        if not isinstance(rows, list):
            return jobs
        for row in rows:
            if not isinstance(row, dict):
                continue
            company = row.get("company") or {}
            location = row.get("location") or {}
            company_name = None
            if isinstance(company, dict):
                company_name = (company.get("display_name") or "").strip() or None
            location_name = None
            if isinstance(location, dict):
                location_name = (location.get("display_name") or "").strip() or None
            jobs.append(
                {
                    "title": (row.get("title") or "").strip(),
                    "company": company_name,
                    "location": location_name,
                    "apply_url": (row.get("redirect_url") or "").strip() or None,
                    "raw_description": row.get("description") or "",
                    "external_job_id": str(row.get("id") or "") or None,
                    "provider": "adzuna",
                    "source": "adzuna",
                }
            )
        return jobs

