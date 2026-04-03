"""Pluggable scraper implementations and factory."""

from app.scrapers.auto_scraper import AutoScraper
from app.scrapers.base import BaseScraper
from app.scrapers.discovery_crawler import discover_job_urls
from app.scrapers.factory import ScraperFactory

__all__ = ["AutoScraper", "BaseScraper", "ScraperFactory", "discover_job_urls"]
