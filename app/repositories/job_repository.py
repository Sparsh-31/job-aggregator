"""Persistence for Job entities with explicit deduplication."""

from datetime import datetime, timedelta, timezone

from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.job import Job


class JobRepository:
    """
    Job persistence with two-step lookup (apply_url, then job_hash) before insert/update.
    """

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def _fetch_candidates_for_upsert(
        self, *, apply_url: str | None, job_hash: str
    ) -> tuple[Job | None, Job | None]:
        """
        Load rows matching apply_url and/or job_hash in a single round-trip when possible.

        Returns (by_url, by_hash) same as separate queries, or (None, row) / (row, None) / etc.
        """

        conditions = [Job.job_hash == job_hash]
        if apply_url:
            conditions.append(Job.apply_url == apply_url)
        stmt = select(Job).where(or_(*conditions))
        result = await self._session.execute(stmt)
        rows = list(result.scalars().unique().all())
        if not rows:
            return None, None
        if len(rows) == 1:
            r = rows[0]
            if apply_url and r.apply_url == apply_url and r.job_hash == job_hash:
                return r, r
            if apply_url and r.apply_url == apply_url:
                return r, None
            return None, r
        by_url = next((r for r in rows if apply_url and r.apply_url == apply_url), None)
        by_hash = next((r for r in rows if r.job_hash == job_hash), None)
        return by_url, by_hash

    def _apply_job_fields(self, row: Job, data: dict) -> None:
        """Copy normalized fields onto an existing ORM instance."""

        row.title = data["title"]
        row.description = data.get("description")
        row.raw_description = data.get("raw_description")
        row.location = data.get("location")
        if data.get("apply_url"):
            row.apply_url = data["apply_url"]
        row.job_type = data.get("job_type")
        row.experience_level = data.get("experience_level")
        row.min_experience = data.get("min_experience")
        row.max_experience = data.get("max_experience")
        row.skills = data.get("skills")
        row.posted_date = data.get("posted_date")
        row.scraped_date = data.get("scraped_date")
        row.expiry_date = data.get("expiry_date")
        row.source_url = data.get("source_url")
        row.job_hash = data["job_hash"]
        row.is_active = True

    async def upsert(self, data: dict) -> tuple[Job, str]:
        """
        Find by apply_url, else by job_hash; update or insert.

        Returns (job, action) where action is 'inserted' or 'updated'.
        """

        existing: Job | None = None
        apply_url = data.get("apply_url")
        by_url, by_hash = await self._fetch_candidates_for_upsert(
            apply_url=apply_url, job_hash=data["job_hash"]
        )

        # Resolve dual-key collisions safely:
        # - If both keys point to different rows, prefer the hash row as canonical target
        #   to avoid setting duplicate job_hash on the apply_url row.
        if by_url is not None and by_hash is not None and by_url.id != by_hash.id:
            existing = by_hash
        else:
            existing = by_url or by_hash

        if existing is not None:
            # Avoid assigning a hash that belongs to another row.
            if by_hash is not None and by_hash.id != existing.id:
                safe_data = dict(data)
                safe_data["job_hash"] = existing.job_hash
                self._apply_job_fields(existing, safe_data)
            else:
                self._apply_job_fields(existing, data)
            await self._session.flush()
            return existing, "updated"

        row = Job(
            company_id=data["company_id"],
            title=data["title"],
            description=data.get("description"),
            raw_description=data.get("raw_description"),
            location=data.get("location"),
            apply_url=data.get("apply_url"),
            job_type=data.get("job_type"),
            experience_level=data.get("experience_level"),
            min_experience=data.get("min_experience"),
            max_experience=data.get("max_experience"),
            skills=data.get("skills"),
            posted_date=data.get("posted_date"),
            scraped_date=data.get("scraped_date"),
            expiry_date=data.get("expiry_date"),
            source_url=data.get("source_url"),
            job_hash=data["job_hash"],
            is_active=True,
        )
        self._session.add(row)
        await self._session.flush()
        return row, "inserted"

    async def deactivate_stale(self, days: int = 30) -> int:
        """
        Set is_active=False for jobs whose scraped_date is older than the cutoff.
        Returns the number of rows matched (updated).
        """

        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        stmt = (
            update(Job)
            .where(Job.scraped_date.isnot(None))
            .where(Job.scraped_date < cutoff)
            .where(Job.is_active.is_(True))
            .values(is_active=False)
        )
        result = await self._session.execute(stmt)
        await self._session.flush()
        return result.rowcount or 0

    async def get_by_id(self, job_id: int) -> Job | None:
        return await self._session.get(Job, job_id)

    async def count_filtered(
        self,
        *,
        location: str | None,
        company: str | None,
        company_id: int | None,
        q: str | None,
        min_exp: int | None,
        max_exp: int | None,
        skills: list[str] | None,
    ) -> int:
        """Count jobs matching list filters."""

        from app.models.company import Company

        stmt = (
            select(func.count())
            .select_from(Job)
            .join(Company, Job.company_id == Company.id)
            .where(Job.is_active.is_(True))
        )
        stmt = self._apply_filters(
            stmt,
            location,
            company,
            company_id,
            q,
            min_exp,
            max_exp,
            skills,
        )
        result = await self._session.execute(stmt)
        return int(result.scalar_one())

    async def list_filtered(
        self,
        *,
        location: str | None,
        company: str | None,
        company_id: int | None,
        q: str | None,
        min_exp: int | None,
        max_exp: int | None,
        skills: list[str] | None,
        page: int,
        limit: int,
    ) -> list[tuple[Job, str]]:
        """Return a page of jobs with company name; newest first by created_at."""

        from app.models.company import Company

        stmt = (
            select(Job, Company.name)
            .select_from(Job)
            .join(Company, Job.company_id == Company.id)
            .where(Job.is_active.is_(True))
        )
        stmt = self._apply_filters(
            stmt,
            location,
            company,
            company_id,
            q,
            min_exp,
            max_exp,
            skills,
        )
        stmt = stmt.order_by(Job.created_at.desc())
        offset = (page - 1) * limit
        stmt = stmt.offset(offset).limit(limit)
        result = await self._session.execute(stmt)
        return [(row[0], str(row[1])) for row in result.all()]

    def _apply_filters(
        self,
        stmt,
        location: str | None,
        company: str | None,
        company_id: int | None,
        q: str | None,
        min_exp: int | None,
        max_exp: int | None,
        skills: list[str] | None,
    ):
        from app.models.company import Company

        if location:
            stmt = stmt.where(Job.location.ilike(f"%{location}%"))
        if company_id is not None:
            stmt = stmt.where(Job.company_id == company_id)
        if company:
            stmt = stmt.where(Company.name.ilike(f"%{company}%"))
        if q:
            pattern = f"%{q}%"
            stmt = stmt.where(
                or_(
                    Job.title.ilike(pattern),
                    Job.description.ilike(pattern),
                )
            )
        if min_exp is not None:
            stmt = stmt.where(
                or_(
                    Job.max_experience.is_(None),
                    Job.max_experience >= min_exp,
                )
            )
        if max_exp is not None:
            stmt = stmt.where(
                or_(
                    Job.min_experience.is_(None),
                    Job.min_experience <= max_exp,
                )
            )
        if skills:
            stmt = stmt.where(Job.skills.overlap(skills))
        return stmt
