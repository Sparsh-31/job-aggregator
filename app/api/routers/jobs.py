"""Public job listing and detail endpoints."""

from fastapi import APIRouter, HTTPException, Query, status

from app.api.deps import JobServiceDep, SessionDep
from app.schemas.job import JobListItem, JobRead
from app.schemas.pagination import PaginatedResponse

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.get("", response_model=PaginatedResponse[JobListItem])
async def list_jobs(
    session: SessionDep,
    service: JobServiceDep,
    location: str | None = Query(None, description="Filter by location substring"),
    company: str | None = Query(None, description="Filter by company name substring"),
    company_id: int | None = Query(None, ge=1, description="Filter by company id"),
    q: str | None = Query(None, description="Search title and description"),
    min_exp: int | None = Query(None, ge=0, description="Experience filter lower bound"),
    max_exp: int | None = Query(None, ge=0, description="Experience filter upper bound"),
    skills: list[str] | None = Query(None, description="Skills that overlap job.skills"),
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
) -> PaginatedResponse[JobListItem]:
    result = await service.list_jobs(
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
    await session.commit()
    return result


@router.get("/{job_id}", response_model=JobRead)
async def get_job(
    job_id: int,
    session: SessionDep,
    service: JobServiceDep,
) -> JobRead:
    row = await service.get_job(job_id)
    if row is None:
        await session.rollback()
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    await session.commit()
    return row
