"""Abstract scraper with retries, timeouts, and optional rate limiting."""

from __future__ import annotations

import asyncio
import logging
import random
from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

import httpx

from app.core.config import Settings

if TYPE_CHECKING:
    from app.models.company import Company

logger = logging.getLogger(__name__)

USER_AGENTS: list[str] = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/17.2 Safari/605.1.15",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36",
]


class BaseScraper(ABC):
    """
    Base class for all scrapers: shared HTTP client settings, retries, and pacing.

    Subclasses implement :meth:`fetch_jobs` to return raw job dictionaries
    (pre-normalization).
    """

    def __init__(self, company: Company, settings: Settings) -> None:
        self._company = company
        self._settings = settings
        self.last_run_meta: dict = {}

    @property
    def company(self) -> Company:
        return self._company

    @abstractmethod
    async def fetch_jobs(self) -> list[dict]:
        """
        Fetch all job listings for this company (handles pagination internally).
        """

        raise NotImplementedError

    def _default_headers(self) -> dict[str, str]:
        headers: dict[str, str] = {"User-Agent": random.choice(USER_AGENTS)}
        cfg = self._company.config or {}
        extra = cfg.get("headers")
        if isinstance(extra, dict):
            for k, v in extra.items():
                if isinstance(k, str) and isinstance(v, str):
                    headers[k] = v
        return headers

    async def _domain_delay(self) -> None:
        delay = self._settings.scrape_domain_delay_seconds
        if delay > 0:
            await asyncio.sleep(delay)

    async def _with_retries(self, label: str, func):
        """
        Run ``await func()`` with exponential backoff on failure.
        """

        last_exc: Exception | None = None
        for attempt in range(self._settings.scrape_max_retries):
            try:
                return await func()
            except Exception as exc:  # noqa: BLE001 — scrape resilience
                last_exc = exc
                logger.warning(
                    "%s attempt %s/%s failed: %s",
                    label,
                    attempt + 1,
                    self._settings.scrape_max_retries,
                    exc,
                )
                if attempt < self._settings.scrape_max_retries - 1:
                    backoff = self._settings.scrape_retry_backoff_base ** attempt
                    await asyncio.sleep(backoff)
        assert last_exc is not None
        raise last_exc

    async def _http_get_text(self, url: str) -> str:
        """GET URL and return response text (UTF-8), with retries and timeout."""

        timeout = httpx.Timeout(self._settings.http_timeout_seconds)
        verify = self._settings.scrape_verify_ssl

        async def _do() -> str:
            await self._domain_delay()
            async with httpx.AsyncClient(
                timeout=timeout,
                follow_redirects=True,
                verify=verify,
            ) as client:
                response = await client.get(url, headers=self._default_headers())
                response.raise_for_status()
                return response.text

        return await self._with_retries(f"GET {url}", _do)
