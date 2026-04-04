"""Read-side business logic for job listings."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.job_repository import JobRepository
from app.schemas.job import JobListItem, JobRead
from app.schemas.pagination import PaginatedResponse


class JobService:
    """Coordinates job queries and response shaping."""

    def __init__(self, session: AsyncSession) -> None:
        self._repo = JobRepository(session)

    async def get_job(self, job_id: int) -> JobRead | None:
        row = await self._repo.get_by_id(job_id)
        if row is None or not row.is_active:
            return None
        return JobRead.model_validate(row)

    async def list_jobs(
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
    ) -> PaginatedResponse[JobListItem]:
        total = await self._repo.count_filtered(
            location=location,
            company=company,
            company_id=company_id,
            q=q,
            min_exp=min_exp,
            max_exp=max_exp,
            skills=skills,
        )
        rows = await self._repo.list_filtered(
            location=location,
            company=company,
            company_id=company_id,
            q=q,
            min_exp=min_exp,
            max_exp=max_exp,
            skills=skills,
            page=page,
            limit=limit,
        )
        data = [
            JobListItem.model_validate(job).model_copy(update={"company_name": company_name})
            for job, company_name in rows
        ]
        return PaginatedResponse(data=data, total=total, page=page, limit=limit)
