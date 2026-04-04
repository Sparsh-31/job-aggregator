"""Persistence for Company entities."""

import re

from sqlalchemy.exc import IntegrityError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.company import Company


class CompanyRepository:
    """CRUD and query helpers for companies."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    @staticmethod
    def normalize_name(name: str) -> str:
        lowered = (name or "").strip().lower()
        lowered = lowered.replace("&", " and ")
        lowered = re.sub(r"[^a-z0-9\s]", " ", lowered)
        lowered = re.sub(r"\s+", " ", lowered).strip()
        return lowered

    async def create(self, company: Company) -> Company:
        """Insert a new company and return the managed instance."""

        self._session.add(company)
        await self._session.flush()
        await self._session.refresh(company)
        return company

    async def get_by_normalized_name(self, normalized_name: str) -> Company | None:
        result = await self._session.execute(
            select(Company).where(Company.normalized_name == normalized_name)
        )
        return result.scalar_one_or_none()

    async def get_or_create_by_name(
        self,
        *,
        name: str,
        career_url: str,
        scraper_type: str,
        config: dict | None,
        is_active: bool,
        schedule_scrape: bool = True,
        visible_in_directory: bool = True,
    ) -> tuple[Company, bool]:
        normalized_name = self.normalize_name(name)
        existing = await self.get_by_normalized_name(normalized_name)
        if existing is not None:
            return existing, False

        company = Company(
            name=name.strip(),
            normalized_name=normalized_name,
            career_url=career_url,
            scraper_type=scraper_type,
            config=config,
            is_active=is_active,
            schedule_scrape=schedule_scrape,
            visible_in_directory=visible_in_directory,
        )
        try:
            async with self._session.begin_nested():
                self._session.add(company)
                await self._session.flush()
            await self._session.refresh(company)
            return company, True
        except IntegrityError:
            # Another worker may have inserted same normalized_name; load canonical row.
            existing_after = await self.get_by_normalized_name(normalized_name)
            if existing_after is None:
                raise
            return existing_after, False

    async def get_by_id(self, company_id: int) -> Company | None:
        """Return company by primary key or None."""

        return await self._session.get(Company, company_id)

    async def list_active(self) -> list[Company]:
        """Return all companies flagged is_active (internal / legacy)."""

        result = await self._session.execute(
            select(Company).where(Company.is_active.is_(True)).order_by(Company.id)
        )
        return list(result.scalars().all())

    async def list_for_scheduled_scrape(self) -> list[Company]:
        """Companies eligible for cron batch scrape."""

        result = await self._session.execute(
            select(Company)
            .where(Company.is_active.is_(True))
            .where(Company.schedule_scrape.is_(True))
            .order_by(Company.id)
        )
        return list(result.scalars().all())

    async def count_active_filtered(self, *, q: str | None) -> int:
        """Count active companies visible in public directory, optional name search."""

        stmt = (
            select(func.count())
            .select_from(Company)
            .where(Company.is_active.is_(True))
            .where(Company.visible_in_directory.is_(True))
        )
        if q:
            stmt = stmt.where(Company.name.ilike(f"%{q.strip()}%"))
        result = await self._session.execute(stmt)
        return int(result.scalar_one())

    async def list_active_paginated(
        self,
        *,
        q: str | None,
        page: int,
        limit: int,
    ) -> list[Company]:
        """Page of active + visible_in_directory companies."""

        stmt = (
            select(Company)
            .where(Company.is_active.is_(True))
            .where(Company.visible_in_directory.is_(True))
        )
        if q:
            stmt = stmt.where(Company.name.ilike(f"%{q.strip()}%"))
        stmt = stmt.order_by(Company.created_at.desc())
        offset = (page - 1) * limit
        stmt = stmt.offset(offset).limit(limit)
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def get_active_by_id(self, company_id: int) -> Company | None:
        """Return company if active and visible in public directory."""

        row = await self._session.get(Company, company_id)
        if row is None or not row.is_active:
            return None
        return row
