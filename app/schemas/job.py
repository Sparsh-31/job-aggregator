"""Job API schemas."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class JobRead(BaseModel):
    """Full job detail for GET /jobs/{id}."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    company_id: int
    title: str
    description: str | None
    raw_description: str | None
    location: str | None
    apply_url: str | None
    job_type: str | None
    experience_level: str | None
    min_experience: int | None
    max_experience: int | None
    skills: list[str] | None
    posted_date: datetime | None
    scraped_date: datetime | None
    expiry_date: datetime | None
    source_url: str | None
    job_hash: str
    is_active: bool
    created_at: datetime
    updated_at: datetime


class JobListItem(BaseModel):
    """Condensed job row for list endpoint."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    company_id: int
    company_name: str | None = None
    title: str
    location: str | None
    apply_url: str | None
    job_type: str | None
    min_experience: int | None
    max_experience: int | None
    skills: list[str] | None
    posted_date: datetime | None
    scraped_date: datetime | None
    is_active: bool
