"""Company API schemas."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, field_validator


class CompanyCreate(BaseModel):
    """Payload for registering a scrape target."""

    name: str = Field(min_length=1, max_length=255)
    career_url: str = Field(min_length=1)
    scraper_type: str = Field(
        description="One of: api, html, playwright, auto, greenhouse_api, lever_api, ashby_api, fresherjoblist_wp"
    )
    config: dict[str, Any] | None = None
    is_active: bool = True
    schedule_scrape: bool = True
    visible_in_directory: bool | None = Field(
        default=None,
        description="If null, false for fresherjoblist_wp (feed source), else true",
    )

    @field_validator("scraper_type")
    @classmethod
    def scraper_type_allowed(cls, v: str) -> str:
        allowed = {
            "api",
            "html",
            "playwright",
            "auto",
            "greenhouse_api",
            "lever_api",
            "ashby_api",
            "fresherjoblist_wp",
        }
        if v.lower() not in allowed:
            raise ValueError(f"scraper_type must be one of {allowed}")
        return v.lower()


class CompanyRead(BaseModel):
    """Company returned from the API."""

    model_config = {"from_attributes": True}

    id: int
    name: str
    career_url: str
    scraper_type: str
    config: dict[str, Any] | None
    is_active: bool
    schedule_scrape: bool
    visible_in_directory: bool
    created_at: datetime
    updated_at: datetime


class CompanyUpdate(BaseModel):
    """Partial update for admin."""

    is_active: bool | None = None
    schedule_scrape: bool | None = None
    visible_in_directory: bool | None = None


class CompanyPublicRead(BaseModel):
    """Public company detail (no config; active companies only)."""

    model_config = {"from_attributes": True}

    id: int
    name: str
    career_url: str
    scraper_type: str
    created_at: datetime
