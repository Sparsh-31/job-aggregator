"""JSearch provider client."""

from __future__ import annotations

from typing import Any

import httpx

from app.core.config import Settings


class JSearchProvider:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def fetch_jobs(
        self,
        *,
        query: str = "software developer",
        location: str = "india",
        country: str = "in",
        page: int = 1,
        num_pages: int = 1,
    ) -> list[dict]:
        if not self._settings.jsearch_api_key:
            return []

        url = "https://jsearch.p.rapidapi.com/search"
        params = {
            "query": query,
            "location": location,
            "country": country,
            "page": page,
            "num_pages": num_pages,
            "date_posted": "all",
        }
        headers = {
            "x-rapidapi-key": self._settings.jsearch_api_key,
            "x-rapidapi-host": self._settings.jsearch_api_host,
        }

        timeout = httpx.Timeout(self._settings.http_timeout_seconds)
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            resp = await client.get(url, params=params, headers=headers)
            resp.raise_for_status()
            payload: Any = resp.json()

        data = payload.get("data") if isinstance(payload, dict) else []
        rows = data if isinstance(data, list) else []
        jobs: list[dict] = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            jobs.append(
                {
                    "title": (row.get("job_title") or "").strip(),
                    "company": (row.get("employer_name") or "").strip() or None,
                    "location": (row.get("job_city") or row.get("job_location") or "").strip() or None,
                    "apply_url": (row.get("job_apply_link") or "").strip() or None,
                    "raw_description": row.get("job_description") or "",
                    "external_job_id": str(row.get("job_id") or "") or None,
                    "source_url": row.get("job_google_link"),
                    "provider": "jsearch",
                    "source": "jsearch",
                }
            )
        return jobs

