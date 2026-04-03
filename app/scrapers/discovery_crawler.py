"""Discovery-only crawler for finding likely job/career URLs."""

from __future__ import annotations

from collections import deque
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

_CAREER_HINTS = (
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

_IGNORE_HINTS = (
    "/about",
    "/contact",
    "/privacy",
    "/terms",
    "/cookie",
    "/blog",
    "/news",
    "/investor",
)


def _is_same_domain(seed: str, url: str) -> bool:
    seed_host = (urlparse(seed).netloc or "").lower().replace("www.", "")
    host = (urlparse(url).netloc or "").lower().replace("www.", "")
    return bool(seed_host) and seed_host == host


def _looks_career_like(url: str) -> bool:
    lower = url.lower()
    if any(h in lower for h in _IGNORE_HINTS):
        return False
    return any(h in lower for h in _CAREER_HINTS)


async def discover_job_urls(
    start_url: str,
    *,
    max_pages: int = 40,
    timeout_seconds: float = 15.0,
) -> list[str]:
    """
    Crawl within one domain and return likely job/career pages.

    Discovery-only: no DB writes, no content extraction.
    """

    queue: deque[str] = deque([start_url])
    visited: set[str] = set()
    discovered: set[str] = set()

    async with httpx.AsyncClient(timeout=timeout_seconds, follow_redirects=True) as client:
        while queue and len(visited) < max_pages:
            url = queue.popleft()
            if url in visited:
                continue
            visited.add(url)
            try:
                resp = await client.get(url)
                resp.raise_for_status()
            except Exception:
                continue
            soup = BeautifulSoup(resp.text, "html.parser")
            for a in soup.find_all("a", href=True):
                href = a.get("href")
                if not href:
                    continue
                full = urljoin(url, href).split("#")[0]
                if not _is_same_domain(start_url, full):
                    continue
                if _looks_career_like(full):
                    discovered.add(full)
                if full not in visited and len(queue) < max_pages * 3:
                    queue.append(full)

    return sorted(discovered)

