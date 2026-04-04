"""Company entity — scrape target configuration."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import Boolean, DateTime, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base

if TYPE_CHECKING:
    from app.models.job import Job
    from app.models.scrape_log import ScrapeLog


class Company(Base):
    """
    Represents an employer whose career listings are ingested by a pluggable scraper.
    """

    __tablename__ = "companies"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    normalized_name: Mapped[str | None] = mapped_column(String(255), nullable=True, unique=True)
    career_url: Mapped[str] = mapped_column(Text, nullable=False)
    scraper_type: Mapped[str] = mapped_column(String(32), nullable=False)
    config: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    schedule_scrape: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    visible_in_directory: Mapped[bool] = mapped_column(
        Boolean, default=True, nullable=False
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    jobs: Mapped[list[Job]] = relationship("Job", back_populates="company")
    scrape_logs: Mapped[list[ScrapeLog]] = relationship(
        "ScrapeLog", back_populates="company"
    )
