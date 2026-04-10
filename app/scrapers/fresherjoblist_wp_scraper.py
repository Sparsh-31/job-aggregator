"""WordPress API scraper for FresherJobList tech jobs feed."""

from __future__ import annotations

import html
import logging
import re
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

import httpx
from bs4 import BeautifulSoup

from app.scrapers.base import BaseScraper
from app.scrapers.fresherjoblist_description_sanitizer import (
    sanitize_fresherjoblist_raw_description,
)

logger = logging.getLogger(__name__)

_APPLY_TEXT_HINTS = (
    "apply",
    "click here to apply",
    "apply now",
    "apply for the job",
)
_CAREER_URL_HINTS = (
    "careers",
    "jobs",
    "job",
    "recruit",
    "workday",
    "greenhouse",
    "lever",
    "myworkdayjobs",
)
_NON_JOB_LINK_HINTS = (
    "telegram",
    "instagram",
    "whatsapp",
    "facebook",
    "linkedin.com/share",
    "twitter.com/share",
    "mailto:",
)


class FresherJobListWPScraper(BaseScraper):
    """Pull jobs from WordPress REST API with apply-link extraction."""

    def __init__(self, company, settings) -> None:
        super().__init__(company, settings)
        cfg = company.config or {}
        self._base_api_url = str(
            cfg.get("base_api_url")
            or "https://fresherjoblist.learnsoftechs.com/wp-json/wp/v2/posts"
        ).strip()
        self._category_id = int(cfg.get("category_id") or 55)
        self._max_pages = max(1, int(cfg.get("max_pages") or 10))
        self._per_page = max(1, min(100, int(cfg.get("per_page") or 100)))
        self._site_host = urlparse(str(company.career_url or "")).netloc.lower()

    async def fetch_jobs(self) -> list[dict]:
        timeout = httpx.Timeout(self._settings.http_timeout_seconds)
        verify = self._settings.scrape_verify_ssl
        jobs: list[dict] = []
        processed_pages = 0
        skipped_missing_apply = 0

        async with httpx.AsyncClient(
            timeout=timeout,
            follow_redirects=True,
            verify=verify,
        ) as client:
            for page in range(1, self._max_pages + 1):
                params = {
                    "categories": self._category_id,
                    "per_page": self._per_page,
                    "page": page,
                    "_fields": "id,date,date_gmt,link,title,content",
                }

                async def _fetch_page() -> Any:
                    await self._domain_delay()
                    resp = await client.get(
                        self._base_api_url,
                        headers=self._default_headers(),
                        params=params,
                    )
                    if resp.status_code == 400:
                        # WordPress uses 400 for "rest_post_invalid_page_number".
                        return []
                    resp.raise_for_status()
                    return resp.json()

                payload = await self._with_retries(
                    f"FresherJobList page={page}",
                    _fetch_page,
                )
                rows = payload if isinstance(payload, list) else []
                if not rows:
                    break
                processed_pages += 1

                for row in rows:
                    if not isinstance(row, dict):
                        continue
                    parsed = self._to_internal_job(row)
                    if parsed is None:
                        skipped_missing_apply += 1
                        continue
                    jobs.append(parsed)

        self.last_run_meta = {
            "scraper_type": "fresherjoblist_wp",
            "base_api_url": self._base_api_url,
            "category_id": self._category_id,
            "pages_requested": self._max_pages,
            "pages_processed": processed_pages,
            "per_page": self._per_page,
            "jobs_count": len(jobs),
            "skipped_missing_apply": skipped_missing_apply,
        }
        logger.info(
            "FresherJobList fetched jobs=%s pages=%s skipped_missing_apply=%s",
            len(jobs),
            processed_pages,
            skipped_missing_apply,
        )
        return jobs

    def _to_internal_job(self, payload: dict[str, Any]) -> dict | None:
        title_html = str((payload.get("title") or {}).get("rendered") or "")
        title = html.unescape(BeautifulSoup(title_html, "html.parser").get_text(" ", strip=True))
        source_url = str(payload.get("link") or "").strip()
        raw_html = str((payload.get("content") or {}).get("rendered") or "")
        raw_html = sanitize_fresherjoblist_raw_description(
            raw_html, self._settings.telegram_channel_link
        )

        apply_url = self._extract_apply_url(raw_html, source_url)
        if not apply_url:
            return None

        posted_date = self._parse_posted_date(payload)
        location = self._extract_location(raw_html)
        company_name = self._extract_company_name(title)

        return {
            "title": title,
            "apply_url": apply_url,
            "location": location,
            "raw_description": raw_html,
            "source_url": source_url or None,
            "posted_date": posted_date,
            "provider": "fresherjoblist_wp",
            "source": "fresherjoblist_wp",
            "company_name": company_name,
        }

    def _extract_apply_url(self, raw_html: str, source_url: str) -> str | None:
        soup = BeautifulSoup(raw_html, "html.parser")
        anchors = soup.select("a[href]")
        if not anchors:
            return None

        best_href: str | None = None
        best_score = -10_000
        site_host = self._site_host

        for a in anchors:
            href = str(a.get("href") or "").strip()
            if not href or href.startswith("#"):
                continue
            text = a.get_text(" ", strip=True).lower()
            href_lower = href.lower()
            if any(token in href_lower or token in text for token in _NON_JOB_LINK_HINTS):
                continue
            if "http" not in href_lower:
                continue

            score = 0
            if any(hint in text for hint in _APPLY_TEXT_HINTS):
                score += 60
            if "apply" in href_lower:
                score += 35
            if any(hint in href_lower for hint in _CAREER_URL_HINTS):
                score += 20

            host = urlparse(href).netloc.lower()
            if host and site_host and host != site_host:
                score += 25
            if source_url and href == source_url:
                score -= 100

            if score > best_score:
                best_score = score
                best_href = href

        if best_score < 30:
            return None
        return best_href

    def _extract_company_name(self, title: str) -> str | None:
        if not title:
            return None
        patterns = [
            r"^\s*(.*?)\s+off[-\s]?campus\b",
            r"^\s*(.*?)\s+hiring\b",
            r"^\s*(.*?)\s+recruit",
        ]
        for pattern in patterns:
            m = re.search(pattern, title, flags=re.IGNORECASE)
            if not m:
                continue
            value = re.sub(r"\s+", " ", m.group(1)).strip(" -|:")
            if len(value) >= 2:
                return value
        return None

    def _extract_location(self, raw_html: str) -> str | None:
        text = BeautifulSoup(raw_html, "html.parser").get_text("\n", strip=True)
        m = re.search(r"\bLocation\s*:\s*([^\n|]{2,80})", text, flags=re.IGNORECASE)
        if not m:
            return None
        return re.sub(r"\s+", " ", m.group(1)).strip(" -|:")

    def _parse_posted_date(self, payload: dict[str, Any]) -> datetime | None:
        raw = str(payload.get("date_gmt") or payload.get("date") or "").strip()
        if not raw:
            return None
        try:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt
        except ValueError:
            return None
