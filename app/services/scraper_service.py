"""Orchestrates scraping, normalization, persistence, and stale-job expiry."""

from __future__ import annotations

import logging
from urllib.parse import urlparse

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.exceptions import BadRequestError, NotFoundError
from app.core.hashing import compute_job_hash
from app.models.company import Company
from app.normalizers.job_normalizer import JobNormalizer
from app.repositories.company_repository import CompanyRepository
from app.repositories.job_repository import JobRepository
from app.repositories.scrape_log_repository import ScrapeLogRepository
from app.scrapers.factory import ScraperFactory

logger = logging.getLogger(__name__)
_REJECTION_LOG_SAMPLE_LIMIT = 5

_GENERIC_NON_JOB_TITLES = {
    "home",
    "about",
    "about us",
    "services",
    "solutions",
    "resources",
    "contact",
    "contact us",
    "privacy policy",
    "terms of use",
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

_EXTERNAL_DOMAIN_ALLOWED_PROVIDERS = {
    "greenhouse",
    "ashby",
    "lever",
    "jsearch",
    "adzuna",
    "fresherjoblist_wp",
}

_WEAK_JOB_URL_ALLOWED_PROVIDERS = {
    "fresherjoblist_wp",
}

_NON_APPLY_LINK_HINTS = (
    "telegram",
    "instagram",
    "whatsapp",
    "facebook",
    "linkedin.com/share",
    "twitter.com/share",
)


class ScraperService:
    """
    Fetches companies, runs the scraper factory, normalizes rows, upserts jobs,
    applies the 30-day expiry rule, and writes scrape logs.
    """

    def __init__(
        self,
        session: AsyncSession,
        settings: Settings | None = None,
    ) -> None:
        self._session = session
        self._settings = settings or get_settings()
        self._companies = CompanyRepository(session)
        self._jobs = JobRepository(session)
        self._logs = ScrapeLogRepository(session)
        self._factory = ScraperFactory(self._settings)
        self._normalizer = JobNormalizer()

    async def scrape_company(
        self,
        company_id: int,
        *,
        run_stale_cleanup: bool = True,
    ) -> dict:
        """
        Run a full scrape for one company. Commits are the caller's responsibility
        (session is injected).

        When ``run_stale_cleanup`` is False, the 30-day deactivation step is skipped
        (used by batch scheduler, which runs it once at the end).
        """

        company = await self._companies.get_by_id(company_id)
        if company is None:
            raise NotFoundError(f"Company {company_id} not found")
        if not company.is_active:
            raise BadRequestError(f"Company {company_id} is inactive")

        log_row = await self._logs.start(company_id)
        inserted = 0
        updated = 0

        try:
            scraper = self._factory.create(company)
            raw_jobs = await scraper.fetch_jobs()
            scrape_meta = getattr(scraper, "last_run_meta", {}) or {}
            rejection_stats: dict[str, int] = {}
            rejection_samples: dict[str, int] = {}
            logger.info(
                "Scrape company_id=%s raw_jobs=%s meta=%s",
                company_id,
                len(raw_jobs),
                scrape_meta,
            )

            for raw in raw_jobs:
                try:
                    target_company = await self._resolve_target_company(company, raw)
                    normalized = self._normalizer.normalize(raw)
                    valid, reason = self._validate_candidate(
                        normalized,
                        target_company.career_url,
                        target_company.config or {},
                    )
                    if not valid:
                        rejection_stats[reason] = rejection_stats.get(reason, 0) + 1
                        sampled = rejection_samples.get(reason, 0)
                        if sampled < _REJECTION_LOG_SAMPLE_LIMIT:
                            logger.info(
                                "Reject job company_id=%s reason=%s title=%r apply_url=%r",
                                company_id,
                                reason,
                                normalized.get("title"),
                                normalized.get("apply_url"),
                            )
                            rejection_samples[reason] = sampled + 1
                        continue

                    normalized["company_id"] = target_company.id
                    normalized["job_hash"] = compute_job_hash(
                        target_company.id,
                        normalized["title"],
                        normalized.get("location"),
                    )
                    # Isolate each row in a SAVEPOINT so one bad row
                    # does not rollback all previously processed rows.
                    async with self._session.begin_nested():
                        _, action = await self._jobs.upsert(normalized)
                    if action == "inserted":
                        inserted += 1
                    else:
                        updated += 1
                except Exception as exc:  # noqa: BLE001 — skip bad cards
                    logger.warning("Skip malformed job row: %s", exc)
                    rejection_stats["upsert_error"] = rejection_stats.get("upsert_error", 0) + 1
                    continue

            stale_count = 0
            if run_stale_cleanup:
                stale_count = await self._jobs.deactivate_stale(days=30)
            quality_meta = {
                "accepted_count": inserted + updated,
                "rejected_count": sum(rejection_stats.values()),
                "rejection_reasons": rejection_stats,
            }
            if rejection_stats:
                logger.info(
                    "Rejection summary company_id=%s reasons=%s",
                    company_id,
                    rejection_stats,
                )
            await self._logs.finish_success(
                log_row,
                jobs_inserted=inserted,
                jobs_updated=updated,
                extra={
                    "stale_deactivated": stale_count,
                    "scrape_meta": scrape_meta,
                    "quality": quality_meta,
                },
            )
            await self._session.commit()
            logger.info(
                "Scrape finished company_id=%s inserted=%s updated=%s stale=%s",
                company_id,
                inserted,
                updated,
                stale_count,
            )
            return {
                "company_id": company_id,
                "inserted": inserted,
                "updated": updated,
                "stale_deactivated": stale_count,
                "scrape_meta": scrape_meta,
                "quality": quality_meta,
            }
        except Exception as exc:
            logger.exception("Scrape failed company_id=%s", company_id)
            await self._logs.finish_failure(log_row, str(exc))
            await self._session.commit()
            raise

    async def _resolve_target_company(self, default_company: Company, raw: dict) -> Company:
        """
        Resolve employer entity for row-level company data.

        For most scrapers this returns ``default_company``.
        For multi-employer feeds (e.g. FresherJobList), raw rows may include ``company_name``.
        """

        raw_name = str(raw.get("company_name") or "").strip()
        if not raw_name:
            return default_company

        default_normalized = self._companies.normalize_name(default_company.name)
        target_normalized = self._companies.normalize_name(raw_name)
        if not target_normalized or target_normalized == default_normalized:
            return default_company

        company_url = str(raw.get("source_url") or default_company.career_url or "").strip()
        source_provider = str(
            raw.get("provider")
            or (default_company.config or {}).get("provider")
            or "fresherjoblist_wp"
        ).strip()

        company, _ = await self._companies.get_or_create_by_name(
            name=raw_name,
            career_url=company_url or default_company.career_url,
            scraper_type="api",
            config={"provider": source_provider, "source": "derived_from_feed"},
            is_active=True,
            schedule_scrape=False,
            visible_in_directory=True,
        )
        return company

    async def scrape_all_active(self) -> dict:
        """
        Scrape every company that is active and has schedule_scrape=True.
        """

        companies = await self._companies.list_for_scheduled_scrape()
        results: list[dict] = []
        errors: list[dict] = []

        for company in companies:
            try:
                r = await self.scrape_company(
                    company.id,
                    run_stale_cleanup=False,
                )
                results.append(r)
            except Exception as exc:  # noqa: BLE001
                errors.append({"company_id": company.id, "error": str(exc)})

        stale_total = await self._jobs.deactivate_stale(days=30)
        await self._session.commit()
        return {
            "companies_ok": len(results),
            "companies_failed": len(errors),
            "errors": errors,
            "stale_deactivated_global": stale_total,
        }

    async def create_company(self, payload: dict) -> tuple[Company, bool]:
        """
        Create a company or return the existing row for the same normalized name.

        Returns (company, created) where ``created`` is False if a row already existed.
        """

        scraper_type = str(payload["scraper_type"]).lower()
        schedule_scrape = bool(payload.get("schedule_scrape", True))
        if "visible_in_directory" in payload and payload["visible_in_directory"] is not None:
            visible_in_directory = bool(payload["visible_in_directory"])
        else:
            visible_in_directory = False if scraper_type == "fresherjoblist_wp" else True

        company, created = await self._companies.get_or_create_by_name(
            name=payload["name"],
            career_url=payload["career_url"],
            scraper_type=scraper_type,
            config=payload.get("config"),
            is_active=payload.get("is_active", True),
            schedule_scrape=schedule_scrape,
            visible_in_directory=visible_in_directory,
        )
        await self._session.commit()
        if created:
            await self._session.refresh(company)
        return company, created

    async def update_company(self, company_id: int, payload: dict) -> Company:
        """Partial update for admin; unknown keys ignored."""

        company = await self._companies.get_by_id(company_id)
        if company is None:
            raise NotFoundError(f"Company {company_id} not found")

        if "is_active" in payload and payload["is_active"] is not None:
            company.is_active = bool(payload["is_active"])
        if "schedule_scrape" in payload and payload["schedule_scrape"] is not None:
            company.schedule_scrape = bool(payload["schedule_scrape"])
        if "visible_in_directory" in payload and payload["visible_in_directory"] is not None:
            company.visible_in_directory = bool(payload["visible_in_directory"])

        await self._session.commit()
        await self._session.refresh(company)
        return company

    def _validate_candidate(
        self,
        normalized: dict,
        company_url: str,
        company_config: dict,
    ) -> tuple[bool, str]:
        title = str(normalized.get("title") or "").strip()
        apply_url = str(normalized.get("apply_url") or "").strip()
        description = str(normalized.get("description") or "").strip()
        if not title:
            return False, "missing_title"
        if not apply_url:
            return False, "missing_apply_url"
        if not (apply_url.startswith("http://") or apply_url.startswith("https://")):
            return False, "invalid_apply_url"

        title_lower = " ".join(title.lower().split())
        if title_lower in _GENERIC_NON_JOB_TITLES:
            return False, "generic_title"
        if len(title) < 3:
            return False, "short_title"

        url_lower = apply_url.lower()
        if any(token in url_lower for token in _NON_APPLY_LINK_HINTS):
            return False, "non_apply_url"
        if any(hint in url_lower for hint in _NON_JOB_URL_HINTS):
            return False, "non_job_url"
        provider = str(company_config.get("provider") or "").lower()
        if (
            provider not in _WEAK_JOB_URL_ALLOWED_PROVIDERS
            and not any(hint in url_lower for hint in _JOB_URL_HINTS)
        ):
            return False, "weak_job_url"

        if provider not in _EXTERNAL_DOMAIN_ALLOWED_PROVIDERS:
            company_host = (urlparse(company_url).netloc or "").lower().replace("www.", "")
            apply_host = (urlparse(apply_url).netloc or "").lower().replace("www.", "")
            if company_host and apply_host and company_host not in apply_host:
                return False, "external_domain_url"

        if description and len(description) < 10:
            return False, "low_description_quality"
        return True, "ok"
