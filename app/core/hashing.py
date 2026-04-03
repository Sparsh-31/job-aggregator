"""Stable job identity hashing for deduplication."""

import hashlib


def compute_job_hash(company_id: int, title: str, location: str | None) -> str:
    """
    Compute SHA-256 hex digest of company_id + normalized title + normalized location.
    """

    normalized_title = (title or "").strip().lower()
    normalized_location = (location or "").strip().lower()
    payload = f"{company_id}|{normalized_title}|{normalized_location}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
