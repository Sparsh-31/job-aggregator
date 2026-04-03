"""Maps company.scraper_type to a concrete scraper class."""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.core.config import Settings
from app.scrapers.api_scraper import APIScraper
from app.scrapers.ashby_scraper import AshbyScraper
from app.scrapers.auto_scraper import AutoScraper
from app.scrapers.base import BaseScraper
from app.scrapers.fresherjoblist_wp_scraper import FresherJobListWPScraper
from app.scrapers.greenhouse_scraper import GreenhouseScraper
from app.scrapers.html_scraper import HTMLScraper
from app.scrapers.lever_scraper import LeverScraper
from app.scrapers.playwright_scraper import PlaywrightScraper

if TYPE_CHECKING:
    from app.models.company import Company


class ScraperFactory:
    """
    Builds scraper instances without coupling orchestration code to concrete types.
    """

    _registry: dict[str, type[BaseScraper]] = {
        "html": HTMLScraper,
        "api": APIScraper,
        "playwright": PlaywrightScraper,
        "auto": AutoScraper,
        "greenhouse_api": GreenhouseScraper,
        "lever_api": LeverScraper,
        "ashby_api": AshbyScraper,
        "fresherjoblist_wp": FresherJobListWPScraper,
    }

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def create(self, company: Company) -> BaseScraper:
        """
        Instantiate the scraper implementation for the company's ``scraper_type``.
        """

        cfg = company.config or {}
        provider = str(cfg.get("provider") or "").lower()
        if provider == "greenhouse":
            cls = GreenhouseScraper
        elif provider == "lever":
            cls = LeverScraper
        elif provider == "ashby":
            cls = AshbyScraper
        elif provider == "fresherjoblist_wp":
            cls = FresherJobListWPScraper
        else:
            key = (company.scraper_type or "").lower()
            cls = self._registry.get(key)
        if cls is None:
            raise ValueError(
                f"Unknown scraper_type {company.scraper_type!r}; "
                f"expected one of {sorted(self._registry)}"
            )
        return cls(company, self._settings)
