"""HTML career page scraper using configurable CSS selectors (MVP reference implementation)."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from app.parsers.html_job_parser import HTMLJobListParser
from app.scrapers.base import BaseScraper

if TYPE_CHECKING:
    from app.core.config import Settings
    from app.models.company import Company

logger = logging.getLogger(__name__)


class HTMLScraper(BaseScraper):
    """
    Fetches ``company.career_url`` and parses listing markup via :class:`HTMLJobListParser`.

    Optional ``config.pagination``:

    - ``page_param``: query key (e.g. ``page``)
    - ``max_pages``: number of pages to fetch (default ``1``)
    - ``start_page``: first page index (default ``1``)
    """

    def __init__(self, company: Company, settings: Settings) -> None:
        super().__init__(company, settings)
        self._parser = HTMLJobListParser()

    def _page_url(self, base_url: str, page_param: str | None, page: int) -> str:
        if not page_param:
            return base_url
        sep = "&" if "?" in base_url else "?"
        return f"{base_url}{sep}{page_param}={page}"

    async def fetch_jobs(self) -> list[dict]:
        cfg = self.company.config or {}
        mode = str(cfg.get("scraper_mode") or "config_then_auto").lower()
        pagination = cfg.get("pagination") or {}
        max_pages = max(1, int(pagination.get("max_pages") or 1))
        start_page = int(pagination.get("start_page") or 1)
        page_param = pagination.get("page_param")
        job_list_url = cfg.get("job_list_url")

        all_jobs: list[dict] = []
        base_url = str(job_list_url or self.company.career_url)
        page_meta: list[dict] = []

        for page in range(start_page, start_page + max_pages):
            url = self._page_url(base_url, page_param, page) if page_param else base_url
            try:
                html = await self._http_get_text(url)
            except Exception as exc:  # noqa: BLE001
                logger.error("HTML scraper failed for %s: %s", url, exc)
                break

            parsed = self._parser.parse_with_meta(html, url, cfg)
            batch = parsed["jobs"]
            page_info = parsed["meta"] | {"page_url": url}
            page_meta.append(page_info)
            if not batch:
                break
            all_jobs.extend(batch)
            if not page_param:
                break

        strategy_used = "none"
        confidence = 0.0
        dynamic_suspected = False
        if page_meta:
            strategy_used = page_meta[-1].get("strategy_used", "none")
            confidence = float(page_meta[-1].get("confidence", 0.0))
            dynamic_suspected = bool(
                page_meta[-1].get("dynamic_signals", {}).get("dynamic_suspected", False)
            )
        self.last_run_meta = {
            "scraper_type": "html",
            "base_url": base_url,
            "scraper_mode": mode,
            "strategy_used": strategy_used,
            "jobs_count": len(all_jobs),
            "confidence": confidence,
            "dynamic_suspected": dynamic_suspected,
            "pages": page_meta,
            "fallback_recommended": len(all_jobs) == 0 and dynamic_suspected,
        }
        return all_jobs
