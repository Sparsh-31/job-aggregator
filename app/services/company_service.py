"""Read-side business logic for public company listings."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.company_repository import CompanyRepository
from app.schemas.company import CompanyPublicRead
from app.schemas.pagination import PaginatedResponse


class CompanyService:
    """Active companies only for public API."""

    def __init__(self, session: AsyncSession) -> None:
        self._repo = CompanyRepository(session)

    async def get_active(self, company_id: int) -> CompanyPublicRead | None:
        row = await self._repo.get_active_by_id(company_id)
        if row is None:
            return None
        return CompanyPublicRead.model_validate(row)

    async def list_active(
        self,
        *,
        q: str | None,
        page: int,
        limit: int,
    ) -> PaginatedResponse[CompanyPublicRead]:
        total = await self._repo.count_active_filtered(q=q)
        rows = await self._repo.list_active_paginated(q=q, page=page, limit=limit)
        data = [CompanyPublicRead.model_validate(r) for r in rows]
        return PaginatedResponse(data=data, total=total, page=page, limit=limit)
