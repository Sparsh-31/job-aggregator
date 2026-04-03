"""Playwright-based scraper for JS-rendered career pages."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from playwright.async_api import TimeoutError as PlaywrightTimeoutError
from playwright.async_api import async_playwright

from app.parsers.html_job_parser import HTMLJobListParser
from app.scrapers.base import BaseScraper

if TYPE_CHECKING:
    from app.core.config import Settings
    from app.models.company import Company

logger = logging.getLogger(__name__)


class PlaywrightScraper(BaseScraper):
    """
    Browser-based scraper that captures rendered HTML, then applies parser strategy.
    """

    def __init__(self, company: Company, settings: Settings) -> None:
        super().__init__(company, settings)
        self._parser = HTMLJobListParser()

    async def fetch_jobs(self) -> list[dict]:
        cfg = self.company.config or {}
        timeout_ms = int(float(self._settings.http_timeout_seconds) * 1000)
        wait_ms = int(cfg.get("playwright_wait_ms") or 1500)
        mode = str(cfg.get("scraper_mode") or "auto_then_config").lower()
        target_url = str(cfg.get("job_list_url") or self.company.career_url)
        listing_ready_selector = cfg.get("listing_ready_selector")
        actions = cfg.get("playwright_actions") or []

        html = ""
        try:
            async with async_playwright() as pw:
                browser = await pw.chromium.launch(headless=True)
                context = await browser.new_context(
                    user_agent=self._default_headers().get("User-Agent")
                )
                page = await context.new_page()
                await page.goto(target_url, wait_until="domcontentloaded", timeout=timeout_ms)
                await self._run_actions(page, actions, timeout_ms)
                if listing_ready_selector:
                    await page.wait_for_selector(str(listing_ready_selector), timeout=timeout_ms)
                try:
                    await page.wait_for_load_state("networkidle", timeout=timeout_ms)
                except PlaywrightTimeoutError:
                    logger.warning("Playwright networkidle timeout for %s", target_url)
                if wait_ms > 0:
                    await page.wait_for_timeout(wait_ms)
                html = await page.content()
                await context.close()
                await browser.close()
        except Exception as exc:  # noqa: BLE001
            logger.error("Playwright scraper failed for %s: %s", target_url, exc)
            self.last_run_meta = {
                "scraper_type": "playwright",
                "scraper_mode": mode,
                "jobs_count": 0,
                "confidence": 0.0,
                "error": str(exc),
            }
            return []

        parsed = self._parser.parse_with_meta(html, target_url, cfg)
        jobs = parsed["jobs"]
        meta = parsed["meta"]
        self.last_run_meta = {
            "scraper_type": "playwright",
            "target_url": target_url,
            "scraper_mode": mode,
            "strategy_used": meta.get("strategy_used"),
            "jobs_count": len(jobs),
            "confidence": float(meta.get("confidence", 0.0)),
            "dynamic_suspected": bool(meta.get("dynamic_signals", {}).get("dynamic_suspected", False)),
            "fallback_recommended": False,
        }
        return jobs

    async def _run_actions(self, page, actions: list, timeout_ms: int) -> None:
        for action in actions:
            if not isinstance(action, dict):
                continue
            kind = str(action.get("type", "")).lower()
            selector = action.get("selector")
            if kind == "wait":
                duration_ms = int(action.get("ms", 1200))
                await page.wait_for_timeout(duration_ms)
            elif kind == "wait_for_selector" and selector:
                await page.wait_for_selector(str(selector), timeout=timeout_ms)
            elif kind == "click" and selector:
                await page.click(str(selector), timeout=timeout_ms)
            elif kind == "fill" and selector:
                value = str(action.get("value", ""))
                await page.fill(str(selector), value, timeout=timeout_ms)
            elif kind == "select" and selector:
                value = action.get("value")
                label = action.get("label")
                if value is not None:
                    await page.select_option(str(selector), value=str(value), timeout=timeout_ms)
                elif label is not None:
                    await page.select_option(str(selector), label=str(label), timeout=timeout_ms)
            elif kind == "press" and selector:
                key = str(action.get("key", "Enter"))
                await page.press(str(selector), key, timeout=timeout_ms)
            elif kind == "scroll_bottom":
                repeats = max(1, int(action.get("repeats", 3)))
                pause_ms = max(100, int(action.get("pause_ms", 800)))
                for _ in range(repeats):
                    await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                    await page.wait_for_timeout(pause_ms)
            elif kind == "click_all" and selector:
                pause_ms = max(100, int(action.get("pause_ms", 400)))
                max_clicks = max(1, int(action.get("max_clicks", 20)))
                for _ in range(max_clicks):
                    matches = page.locator(str(selector))
                    count = await matches.count()
                    if count <= 0:
                        break
                    try:
                        await matches.first.click(timeout=timeout_ms)
                    except Exception:  # noqa: BLE001
                        break
                    await page.wait_for_timeout(pause_ms)
            elif kind == "click_until_gone" and selector:
                pause_ms = max(100, int(action.get("pause_ms", 700)))
                max_clicks = max(1, int(action.get("max_clicks", 30)))
                for _ in range(max_clicks):
                    target = page.locator(str(selector))
                    count = await target.count()
                    if count <= 0:
                        break
                    try:
                        await target.first.click(timeout=timeout_ms)
                    except Exception:  # noqa: BLE001
                        break
                    await page.wait_for_timeout(pause_ms)
            elif kind == "wait_for_load_state":
                state = str(action.get("state", "networkidle"))
                try:
                    await page.wait_for_load_state(state, timeout=timeout_ms)
                except PlaywrightTimeoutError:
                    logger.warning("Playwright action wait_for_load_state timeout state=%s", state)
