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
    created_at: datetime
    updated_at: datetime
