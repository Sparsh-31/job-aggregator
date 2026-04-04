"""Public company listing endpoints (active companies only)."""

from fastapi import APIRouter, HTTPException, Query, status

from app.api.deps import CompanyServiceDep, JobServiceDep, SessionDep
from app.schemas.company import CompanyPublicRead
from app.schemas.job import JobListItem
from app.schemas.pagination import PaginatedResponse

router = APIRouter(prefix="/companies", tags=["companies"])


@router.get("", response_model=PaginatedResponse[CompanyPublicRead])
async def list_companies(
    session: SessionDep,
    service: CompanyServiceDep,
    q: str | None = Query(None, description="Filter by company name substring"),
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
) -> PaginatedResponse[CompanyPublicRead]:
    result = await service.list_active(q=q, page=page, limit=limit)
    await session.commit()
    return result


@router.get("/{company_id}", response_model=CompanyPublicRead)
async def get_company(
    company_id: int,
    session: SessionDep,
    service: CompanyServiceDep,
) -> CompanyPublicRead:
    row = await service.get_active(company_id)
    if row is None:
        await session.rollback()
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Company not found")
    await session.commit()
    return row


@router.get("/{company_id}/jobs", response_model=PaginatedResponse[JobListItem])
async def list_company_jobs(
    company_id: int,
    session: SessionDep,
    company_service: CompanyServiceDep,
    job_service: JobServiceDep,
    location: str | None = Query(None, description="Filter by location substring"),
    q: str | None = Query(None, description="Search title and description"),
    min_exp: int | None = Query(None, ge=0, description="Experience filter lower bound"),
    max_exp: int | None = Query(None, ge=0, description="Experience filter upper bound"),
    skills: list[str] | None = Query(None, description="Skills that overlap job.skills"),
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
) -> PaginatedResponse[JobListItem]:
    company = await company_service.get_active(company_id)
    if company is None:
        await session.rollback()
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Company not found")
    result = await job_service.list_jobs(
        location=location,
        company=None,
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
