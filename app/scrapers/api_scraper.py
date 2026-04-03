"""API-style scraper stub for Phase 1 (extend with vendor-specific logic later)."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from app.scrapers.base import BaseScraper

if TYPE_CHECKING:
    from app.core.config import Settings
    from app.models.company import Company

logger = logging.getLogger(__name__)


class APIScraper(BaseScraper):
    """
    Placeholder API scraper: returns no jobs until a concrete integration is added.

    Expected future use: read ``config`` for endpoint URL, auth, and JSON paths.
    """

    async def fetch_jobs(self) -> list[dict]:
        logger.info(
            "APIScraper stub: no jobs fetched for company_id=%s",
            self.company.id,
        )
        return []
