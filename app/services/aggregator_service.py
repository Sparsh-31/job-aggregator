"""Global aggregator ingestion service (JSearch + Adzuna)."""

from __future__ import annotations

import logging
from urllib.parse import urlparse

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.hashing import compute_job_hash
from app.models.company import Company
from app.normalizers.job_normalizer import JobNormalizer
from app.repositories.company_repository import CompanyRepository
from app.repositories.job_repository import JobRepository
from app.services.providers.adzuna_provider import AdzunaProvider
from app.services.providers.jsearch_provider import JSearchProvider

logger = logging.getLogger(__name__)


class AggregatorService:
    """Runs global provider ingestion independent of one company career page."""

    def __init__(self, session: AsyncSession, settings: Settings | None = None) -> None:
        self._session = session
        self._settings = settings or get_settings()
        self._normalizer = JobNormalizer()
        self._jobs = JobRepository(session)
        self._companies = CompanyRepository(session)
        self._jsearch = JSearchProvider(self._settings)
        self._adzuna = AdzunaProvider(self._settings)

    async def run(self, payload: dict) -> dict:
        query = str(payload.get("query") or "software developer")
        location = str(payload.get("location") or "india")
        country = str(payload.get("country") or "in")
        num_pages = max(1, int(payload.get("num_pages") or 1))
        results_per_page = max(1, int(payload.get("results_per_page") or 20))

        provider_summaries: dict[str, dict] = {}

        j_rows = await self._jsearch.fetch_jobs(
            query=query,
            location=location,
            country=country,
            page=1,
            num_pages=num_pages,
        )
        provider_summaries["jsearch"] = await self._ingest_provider_rows(
            j_rows,
            provider="jsearch",
        )

        a_rows = await self._adzuna.fetch_jobs(
            country=country,
            page=1,
            results_per_page=results_per_page,
            what=query,
            where=location,
        )
        provider_summaries["adzuna"] = await self._ingest_provider_rows(
            a_rows,
            provider="adzuna",
        )

        await self._session.commit()
        return {
            "query": query,
            "location": location,
            "country": country,
            "providers": provider_summaries,
        }

    async def _ingest_provider_rows(self, rows: list[dict], *, provider: str) -> dict:
        inserted = 0
        updated = 0
        rejected = 0
        failed = 0
        companies_created = 0
        companies_matched = 0
        for raw in rows:
            try:
                employer_name = str(raw.get("company") or "").strip()
                if not employer_name:
                    rejected += 1
                    continue
                company, was_created = await self._resolve_company(
                    employer_name=employer_name,
                    provider=provider,
                    sample_apply_url=str(raw.get("apply_url") or "").strip() or None,
                )
                if was_created:
                    companies_created += 1
                else:
                    companies_matched += 1
                normalized = self._normalizer.normalize(raw)
                if not self._is_valid_for_aggregator(normalized):
                    rejected += 1
                    continue
                normalized["company_id"] = company.id
                normalized["job_hash"] = compute_job_hash(
                    company.id,
                    normalized["title"],
                    normalized.get("location"),
                )
                async with self._session.begin_nested():
                    _, action = await self._jobs.upsert(normalized)
                if action == "inserted":
                    inserted += 1
                else:
                    updated += 1
            except Exception:  # noqa: BLE001
                failed += 1
        logger.info(
            "Aggregator provider=%s fetched=%s companies_created=%s companies_matched=%s "
            "inserted=%s updated=%s rejected=%s failed=%s",
            provider,
            len(rows),
            companies_created,
            companies_matched,
            inserted,
            updated,
            rejected,
            failed,
        )
        return {
            "provider": provider,
            "fetched": len(rows),
            "companies_created": companies_created,
            "companies_matched": companies_matched,
            "inserted": inserted,
            "updated": updated,
            "rejected": rejected,
            "failed": failed,
        }

    async def _resolve_company(
        self,
        *,
        employer_name: str,
        provider: str,
        sample_apply_url: str | None,
    ) -> tuple[Company, bool]:
        career_url = f"https://{provider}.local/aggregator"
        if sample_apply_url:
            parsed = urlparse(sample_apply_url)
            if parsed.scheme and parsed.netloc:
                career_url = f"{parsed.scheme}://{parsed.netloc}"
        company, created = await self._companies.get_or_create_by_name(
            name=employer_name,
            career_url=career_url,
            scraper_type="auto",
            config={"auto_created_by_aggregator": True, "provider": provider},
            is_active=True,
            schedule_scrape=False,
            visible_in_directory=True,
        )
        return company, created

    def _is_valid_for_aggregator(self, normalized: dict) -> bool:
        title = str(normalized.get("title") or "").strip()
        apply_url = str(normalized.get("apply_url") or "").strip()
        if not title or len(title) < 3:
            return False
        if not apply_url:
            return False
        parsed = urlparse(apply_url)
        return bool(parsed.scheme and parsed.netloc)

