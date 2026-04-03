"""Automatic scraper orchestration: HTML first, Playwright fallback."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from app.scrapers.base import BaseScraper
from app.scrapers.html_scraper import HTMLScraper
from app.scrapers.playwright_scraper import PlaywrightScraper

if TYPE_CHECKING:
    from app.core.config import Settings
    from app.models.company import Company

logger = logging.getLogger(__name__)


class AutoScraper(BaseScraper):
    """
    Tries HTML extraction first, then falls back to Playwright for dynamic pages.
    """

    async def fetch_jobs(self) -> list[dict]:
        cfg = self.company.config or {}
        allow_playwright_fallback = bool(cfg.get("allow_playwright_fallback", True))
        playwright_actions = cfg.get("playwright_actions") or []
        prefer_playwright_when_actions = bool(cfg.get("prefer_playwright_when_actions", True))
        html_scraper = HTMLScraper(self.company, self._settings)
        html_jobs = await html_scraper.fetch_jobs()
        html_meta = getattr(html_scraper, "last_run_meta", {})

        html_confidence = float(html_meta.get("confidence", 0.0))
        dynamic_suspected = bool(html_meta.get("dynamic_suspected", False))
        blocked_by_confidence = False
        pages = html_meta.get("pages") or []
        if pages and isinstance(pages, list):
            blocked_by_confidence = bool(pages[-1].get("blocked_by_confidence", False))
        should_fallback = (
            len(html_jobs) == 0
            or html_confidence < 0.35
            or blocked_by_confidence
            or bool(html_meta.get("fallback_recommended", False))
            or (
                prefer_playwright_when_actions
                and isinstance(playwright_actions, list)
                and len(playwright_actions) > 0
            )
        )

        if should_fallback and allow_playwright_fallback:
            logger.info(
                "AutoScraper: HTML insufficient (jobs=%s confidence=%.2f dynamic=%s blocked=%s). "
                "Falling back to Playwright for company_id=%s.",
                len(html_jobs),
                html_confidence,
                dynamic_suspected,
                blocked_by_confidence,
                self.company.id,
            )
            pw_scraper = PlaywrightScraper(self.company, self._settings)
            pw_jobs = await pw_scraper.fetch_jobs()
            pw_meta = getattr(pw_scraper, "last_run_meta", {})
            self.last_run_meta = {
                "scraper_type": "auto",
                "primary": html_meta,
                "fallback": pw_meta,
                "fallback_used": True,
                "jobs_count": len(pw_jobs),
                "strategy_used": pw_meta.get("strategy_used"),
                "confidence": pw_meta.get("confidence", 0.0),
                "fallback_reason": {
                    "html_jobs": len(html_jobs),
                    "html_confidence": html_confidence,
                    "dynamic_suspected": dynamic_suspected,
                    "blocked_by_confidence": blocked_by_confidence,
                    "configured_playwright_actions": len(playwright_actions)
                    if isinstance(playwright_actions, list)
                    else 0,
                    "prefer_playwright_when_actions": prefer_playwright_when_actions,
                },
            }
            return pw_jobs

        self.last_run_meta = {
            "scraper_type": "auto",
            "primary": html_meta,
            "fallback_used": False,
            "jobs_count": len(html_jobs),
            "strategy_used": html_meta.get("strategy_used"),
            "confidence": html_meta.get("confidence", 0.0),
            "fallback_allowed": allow_playwright_fallback,
        }
        return html_jobs

