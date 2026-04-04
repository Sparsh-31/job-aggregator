"""Admin endpoints protected by ``X-Admin-Key``."""

from fastapi import APIRouter, Depends, HTTPException, Response, status

from app.api.deps import (
    AggregatorServiceDep,
    ScraperServiceDep,
    TelegramNotificationServiceDep,
)
from app.core.exceptions import BadRequestError, NotFoundError
from app.core.security import require_admin_key
from app.schemas.aggregate import AggregateRunRequest
from app.schemas.company import CompanyCreate, CompanyRead, CompanyUpdate

router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_admin_key)])


@router.post("/companies", response_model=CompanyRead)
async def create_company(
    body: CompanyCreate,
    response: Response,
    service: ScraperServiceDep,
) -> CompanyRead:
    company, created = await service.create_company(body.model_dump())
    response.status_code = (
        status.HTTP_201_CREATED if created else status.HTTP_200_OK
    )
    return CompanyRead.model_validate(company)


@router.patch("/companies/{company_id}", response_model=CompanyRead)
async def update_company(
    company_id: int,
    body: CompanyUpdate,
    service: ScraperServiceDep,
) -> CompanyRead:
    try:
        company = await service.update_company(
            company_id,
            body.model_dump(exclude_unset=True),
        )
        return CompanyRead.model_validate(company)
    except NotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc


@router.post("/scrape/{company_id}")
async def trigger_scrape(
    company_id: int,
    service: ScraperServiceDep,
) -> dict:
    try:
        return await service.scrape_company(company_id)
    except NotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except BadRequestError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from exc


@router.post("/aggregate/run")
async def trigger_aggregate_run(
    body: AggregateRunRequest,
    service: AggregatorServiceDep,
) -> dict:
    try:
        return await service.run(body.model_dump())
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from exc


@router.post("/notifications/telegram/run")
async def trigger_telegram_notifications(
    service: TelegramNotificationServiceDep,
) -> dict:
    try:
        return await service.send_latest_jobs_alert()
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from exc
