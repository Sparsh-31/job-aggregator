"""Schemas for global aggregator run endpoint."""

from pydantic import BaseModel, Field


class AggregateRunRequest(BaseModel):
    query: str = Field(default="software developer")
    location: str = Field(default="india")
    country: str = Field(default="in")
    num_pages: int = Field(default=1, ge=1, le=10)
    results_per_page: int = Field(default=20, ge=1, le=100)

