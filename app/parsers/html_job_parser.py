"""Parse HTML career pages with selector and heuristic strategies."""

from __future__ import annotations

import logging
import re
from typing import Any
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Tag

logger = logging.getLogger(__name__)

_JOB_HINT_WORDS = (
    "job",
    "career",
    "position",
    "opening",
    "apply",
    "developer",
    "engineer",
    "manager",
    "analyst",
)

_NON_JOB_TITLE_WORDS = {
    "services",
    "solutions",
    "resources",
    "about us",
    "contact us",
    "privacy policy",
    "terms of use",
    "home",
}

_NON_JOB_URL_HINTS = (
    "/about",
    "/contact",
    "/services",
    "/solutions",
    "/resource",
    "/blog",
    "/privacy",
    "/terms",
    "/cookie",
    "/investor",
)

_JOB_URL_HINTS = (
    "/career",
    "/careers",
    "/job",
    "/jobs",
    "/opening",
    "/openings",
    "/apply",
    "/vacancy",
    "/work-with-us",
)


def _detect_dynamic_html(html: str) -> dict:
    """Return heuristic indicators that the page is JavaScript-rendered."""

    lower = html.lower()
    script_count = lower.count("<script")
    next_data = "__next_data__" in lower or "id=\"__next\"" in lower
    hydration_markers = "data-reactroot" in lower or "ng-version" in lower
    has_job_words = any(word in lower for word in _JOB_HINT_WORDS)
    dynamic_suspected = script_count > 20 and (next_data or hydration_markers or not has_job_words)
    return {
        "script_count": script_count,
        "next_data": next_data,
        "hydration_markers": hydration_markers,
        "dynamic_suspected": dynamic_suspected,
    }


class HTMLJobListParser:
    """
    Extract job dicts from raw HTML using one of multiple strategies.

    Supported modes (config key: ``scraper_mode``):
    - ``config_only``: strict selector parsing only
    - ``auto_only``: heuristic extraction only
    - ``config_then_auto``: selectors first, then heuristic fallback
    - ``auto_then_config``: heuristic first, then selectors fallback
    """

    def parse(self, html: str, page_url: str, config: dict[str, Any] | None) -> list[dict]:
        """Backwards-compatible shorthand returning just job rows."""

        return self.parse_with_meta(html, page_url, config)["jobs"]

    def parse_with_meta(
        self,
        html: str,
        page_url: str,
        config: dict[str, Any] | None,
    ) -> dict[str, Any]:
        """
        Parse HTML and return a structured result with jobs + extraction metadata.
        """

        cfg = config or {}
        mode = str(cfg.get("scraper_mode") or "config_then_auto").lower()
        debug_enabled = bool(cfg.get("debug"))
        min_confidence = float(cfg.get("min_confidence", 0.60))
        dynamic_signals = _detect_dynamic_html(html)

        strategy_order = {
            "config_only": ["config"],
            "auto_only": ["auto"],
            "config_then_auto": ["config", "auto"],
            "auto_then_config": ["auto", "config"],
        }.get(mode, ["config", "auto"])

        selected_jobs: list[dict] = []
        selected_strategy = "none"
        selected_confidence = 0.0
        selected_match_count = 0
        selected_reasons: dict[str, int] = {}

        for strategy in strategy_order:
            if strategy == "config":
                jobs, confidence, matched_count = self._parse_with_selectors(
                    html=html,
                    page_url=page_url,
                    cfg=cfg,
                    debug_enabled=debug_enabled,
                )
                reasons = {}
            else:
                jobs, confidence, reasons = self._parse_with_heuristics(
                    html=html,
                    page_url=page_url,
                    debug_enabled=debug_enabled,
                )
                matched_count = len(jobs)

            if jobs:
                selected_jobs = jobs
                selected_strategy = strategy
                selected_confidence = confidence
                selected_match_count = matched_count
                selected_reasons = reasons
                break

            # keep last attempt scores for visibility
            selected_strategy = strategy
            selected_confidence = confidence
            selected_match_count = matched_count
            selected_reasons = reasons

        blocked_by_confidence = bool(selected_jobs) and selected_confidence < min_confidence
        if blocked_by_confidence:
            logger.warning(
                "HTMLJobListParser: extracted %d rows from %s but confidence %.3f < threshold %.3f. "
                "Blocking extraction for safety.",
                len(selected_jobs),
                page_url,
                selected_confidence,
                min_confidence,
            )
            selected_jobs = []

        if not selected_jobs:
            logger.warning(
                "HTMLJobListParser: no jobs extracted from %s (mode=%s, strategy=%s). "
                "Dynamic suspected=%s; consider PlaywrightScraper.",
                page_url,
                mode,
                selected_strategy,
                dynamic_signals["dynamic_suspected"],
            )

        return {
            "jobs": selected_jobs,
            "meta": {
                "mode": mode,
                "strategy_used": selected_strategy,
                "jobs_count": len(selected_jobs),
                "selector_match_count": selected_match_count,
                "confidence": round(float(selected_confidence), 3),
                "min_confidence": round(float(min_confidence), 3),
                "dynamic_signals": dynamic_signals,
                "fallback_used": selected_strategy != strategy_order[0],
                "blocked_by_confidence": blocked_by_confidence,
                "rejection_reasons": selected_reasons,
            },
        }

    def _parse_with_selectors(
        self,
        *,
        html: str,
        page_url: str,
        cfg: dict[str, Any],
        debug_enabled: bool,
    ) -> tuple[list[dict], float, int]:
        list_sel = cfg.get("list_selector") or cfg.get("list_item_selector")
        if not list_sel:
            logger.info("HTMLJobListParser(selector): list selector missing, skipping strategy")
            return [], 0.0, 0

        soup = BeautifulSoup(html, "html.parser")
        items = soup.select(str(list_sel))
        logger.info(
            "HTMLJobListParser(selector): selector=%r matched %d elements on %s",
            list_sel,
            len(items),
            page_url,
        )
        if not items:
            return [], 0.0, 0

        title_sel = cfg.get("title_selector")
        link_sel = cfg.get("link_selector", "a")
        loc_sel = cfg.get("location_selector")
        desc_sel = cfg.get("description_selector")

        results: list[dict] = []
        for item in items:
            try:
                title_el = item.select_one(title_sel) if title_sel else None
                if title_el is None:
                    title_el = item.select_one(link_sel)
                if title_el is None:
                    continue
                title = title_el.get_text(strip=True)
                if not title:
                    continue

                link_el = item.select_one(link_sel) if link_sel else None
                href = link_el.get("href") if link_el else None
                apply_url = urljoin(page_url, href) if href else None

                location = None
                if loc_sel:
                    loc_el = item.select_one(loc_sel)
                    if loc_el:
                        location = loc_el.get_text(strip=True) or None

                description = None
                if desc_sel:
                    desc_el = item.select_one(desc_sel)
                    if desc_el:
                        description = desc_el.decode_contents()

                results.append(
                    {
                        "title": title,
                        "apply_url": apply_url,
                        "location": location,
                        "description": description,
                        "source_url": page_url,
                    }
                )
            except Exception as exc:  # noqa: BLE001
                logger.debug("HTMLJobListParser(selector): parse error: %s", exc)
                continue

        confidence = self._confidence(results, len(items))
        if debug_enabled and results:
            sample = results[:5]
            logger.info(
                "HTMLJobListParser(selector debug): first %d jobs: %s",
                len(sample),
                [(r.get("title"), r.get("apply_url")) for r in sample],
            )
        return results, confidence, len(items)

    def _parse_with_heuristics(
        self,
        *,
        html: str,
        page_url: str,
        debug_enabled: bool,
    ) -> tuple[list[dict], float, dict[str, int]]:
        soup = BeautifulSoup(html, "html.parser")
        candidates = soup.select("article, li, div")

        results: list[dict] = []
        seen: set[tuple[str, str | None]] = set()
        reject_counts: dict[str, int] = {}

        for node in candidates:
            if not isinstance(node, Tag):
                continue
            card, reason = self._extract_candidate(node, page_url)
            if card is None:
                reject_counts[reason] = reject_counts.get(reason, 0) + 1
                continue
            key = (card["title"].strip().lower(), card.get("apply_url"))
            if key in seen:
                reject_counts["duplicate_candidate"] = reject_counts.get("duplicate_candidate", 0) + 1
                continue
            seen.add(key)
            results.append(card)
            # keep heuristic bounded and fast
            if len(results) >= 100:
                break

        confidence = self._confidence(results, len(results))
        if debug_enabled and results:
            sample = results[:5]
            logger.info(
                "HTMLJobListParser(auto debug): first %d jobs: %s",
                len(sample),
                [(r.get("title"), r.get("apply_url")) for r in sample],
            )
        logger.info("HTMLJobListParser(auto): extracted %d candidates", len(results))
        return results, confidence, reject_counts

    def _extract_candidate(self, node: Tag, page_url: str) -> tuple[dict | None, str]:
        if self._is_in_non_content_region(node):
            return None, "non_content_region"

        links = node.select("a[href]")
        if not links:
            return None, "no_links"
        if len(links) > 10:
            return None, "too_many_links"
        headings = node.select("h1, h2, h3, h4, strong")
        title = ""
        if headings:
            title = headings[0].get_text(" ", strip=True)
        if not title:
            # fallback: take first meaningful link text
            for a in links:
                text = a.get_text(" ", strip=True)
                if text and len(text) > 2 and "more details" not in text.lower():
                    title = text
                    break
        if not title or len(title) < 3:
            return None, "missing_title"
        title_lower = re.sub(r"\s+", " ", title.strip().lower())
        if title_lower in _NON_JOB_TITLE_WORDS:
            return None, "generic_title"
        if title_lower in {"more details", "apply now", "view details"}:
            return None, "cta_title"

        best_link = None
        for a in links:
            text = a.get_text(" ", strip=True).lower()
            href = a.get("href")
            if not href:
                continue
            if any(k in text for k in ("apply", "details", "view", "job")):
                best_link = href
                break
        if best_link is None:
            for a in links:
                href = a.get("href")
                if href and self._looks_like_job_url(href):
                    best_link = href
                    break
        if best_link is None:
            return None, "non_job_url"

        raw_text = node.get_text(" ", strip=True)
        if len(raw_text) < 20:
            return None, "low_text_density"
        location_match = re.search(
            r"\b([A-Z][a-z]+(?:[\s-][A-Z][a-z]+)*(?:,\s*[A-Z]{2,})?)\b",
            raw_text,
        )
        location = location_match.group(1) if location_match else None

        description = raw_text if raw_text else None
        if description and len(description) > 800:
            description = description[:800]

        apply_url = urljoin(page_url, best_link)
        if not self._looks_like_job_url(apply_url):
            return None, "non_job_url"

        return (
            {
                "title": title,
                "apply_url": apply_url,
                "location": location,
                "description": description,
                "source_url": page_url,
            },
            "ok",
        )

    def _confidence(self, rows: list[dict], matched_count: int) -> float:
        if not rows:
            return 0.0
        with_title = sum(1 for r in rows if r.get("title"))
        with_link = sum(1 for r in rows if r.get("apply_url"))
        job_like_urls = sum(1 for r in rows if self._looks_like_job_url(r.get("apply_url")))
        non_generic_titles = sum(
            1
            for r in rows
            if (r.get("title") or "").strip().lower() not in _NON_JOB_TITLE_WORDS
        )
        base = (
            (with_title / len(rows)) * 0.35
            + (with_link / len(rows)) * 0.35
            + (job_like_urls / len(rows)) * 0.2
            + (non_generic_titles / len(rows)) * 0.1
        )
        coverage = min(1.0, len(rows) / max(1, matched_count))
        return max(0.0, min(1.0, base * (0.7 + 0.3 * coverage)))

    def _looks_like_job_url(self, url: str | None) -> bool:
        if not url:
            return False
        lower = url.lower()
        if any(hint in lower for hint in _NON_JOB_URL_HINTS):
            return False
        return any(hint in lower for hint in _JOB_URL_HINTS)

    def _is_in_non_content_region(self, node: Tag) -> bool:
        current: Tag | None = node
        while current is not None and isinstance(current, Tag):
            tag_name = (current.name or "").lower()
            if tag_name in {"header", "footer", "nav"}:
                return True
            attrs = " ".join(
                [*current.get("class", []), current.get("id", "")]  # type: ignore[arg-type]
            ).lower()
            if any(
                token in attrs
                for token in (
                    "header",
                    "footer",
                    "navbar",
                    "navigation",
                    "breadcrumb",
                    "cookie",
                    "newsletter",
                    "social",
                    "sidebar",
                )
            ):
                return True
            current = current.parent if isinstance(current.parent, Tag) else None
        return False
