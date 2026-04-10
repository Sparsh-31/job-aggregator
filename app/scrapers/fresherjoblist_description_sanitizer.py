"""HTML sanitizer rules for FresherJobList raw descriptions."""

from __future__ import annotations

from bs4 import BeautifulSoup, Tag

_INSTAGRAM_BLOCK_HINT = "instagram.com/fresherjoblist"
_TELEGRAM_HOST_HINTS = ("t.me/", "telegram.me/", ".me/")
_TELEGRAM_PATH_HINT = "fresherjoblist"
_CONTAINER_TAGS = ("h1", "h2", "h3", "h4", "h5", "h6", "p", "div", "section", "article", "li")


def _nearest_content_container(tag: Tag) -> Tag:
    return tag.find_parent(_CONTAINER_TAGS) or tag


def sanitize_fresherjoblist_raw_description(
    raw_html: str, telegram_channel_link: str | None
) -> str:
    """Remove unwanted social blocks and rewrite Telegram join link."""
    if not raw_html:
        return raw_html

    soup = BeautifulSoup(raw_html, "html.parser")

    # Remove any block that contains the known Instagram campaign link.
    for anchor in list(soup.select("a[href]")):
        href = str(anchor.get("href") or "").strip().lower()
        if _INSTAGRAM_BLOCK_HINT in href:
            _nearest_content_container(anchor).decompose()

    replacement_link = (telegram_channel_link or "").strip()
    if replacement_link:
        for anchor in soup.select("a[href]"):
            href = str(anchor.get("href") or "").strip().lower()
            container_text = _nearest_content_container(anchor).get_text(" ", strip=True).lower()
            looks_like_fresherjoblist_telegram = (
                _TELEGRAM_PATH_HINT in href
                and any(host_hint in href for host_hint in _TELEGRAM_HOST_HINTS)
            )
            if "join us on telegram" in container_text or looks_like_fresherjoblist_telegram:
                anchor["href"] = replacement_link
                if anchor.has_attr("data-id"):
                    anchor["data-id"] = replacement_link

    return str(soup)
