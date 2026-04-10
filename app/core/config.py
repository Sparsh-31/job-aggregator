"""Application settings loaded from environment variables."""

from functools import lru_cache

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Central configuration for the API, database, scraping, and scheduler."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = Field(default="Job Aggregator API", alias="APP_NAME")
    debug: bool = Field(default=False, alias="DEBUG")

    database_url: str = Field(
        ...,
        alias="DATABASE_URL",
        description="Async SQLAlchemy URL, e.g. postgresql+asyncpg://user:pass@host/db",
    )

    admin_api_key: str = Field(..., alias="ADMIN_API_KEY")

    scrape_cron_hour: int = Field(default=2, ge=0, le=23, alias="SCRAPE_CRON_HOUR")
    scrape_cron_minute: int = Field(default=0, ge=0, le=59, alias="SCRAPE_CRON_MINUTE")
    fresherjoblist_company_id: int | None = Field(
        default=None,
        ge=1,
        alias="FRESHERJOBLIST_COMPANY_ID",
    )
    fresherjoblist_cron_hour: int = Field(
        default=23,
        ge=0,
        le=23,
        alias="FRESHERJOBLIST_CRON_HOUR",
    )
    fresherjoblist_cron_minute: int = Field(
        default=0,
        ge=0,
        le=59,
        alias="FRESHERJOBLIST_CRON_MINUTE",
    )
    http_timeout_seconds: float = Field(default=30.0, gt=0, alias="HTTP_TIMEOUT_SECONDS")
    scrape_max_retries: int = Field(default=3, ge=1, alias="SCRAPE_MAX_RETRIES")
    scrape_retry_backoff_base: float = Field(
        default=1.5, gt=1.0, alias="SCRAPE_RETRY_BACKOFF_BASE"
    )
    scrape_domain_delay_seconds: float = Field(
        default=1.0, ge=0, alias="SCRAPE_DOMAIN_DELAY_SECONDS"
    )

    scrape_verify_ssl: bool = Field(
        default=True,
        alias="SCRAPE_VERIFY_SSL",
        description="Whether scrapers should verify TLS certificates (disable only in dev).",
    )

    jsearch_api_key: str | None = Field(default=None, alias="JSEARCH_API_KEY")
    jsearch_api_host: str = Field(default="jsearch.p.rapidapi.com", alias="JSEARCH_API_HOST")

    adzuna_app_id: str | None = Field(default=None, alias="ADZUNA_APP_ID")
    adzuna_app_key: str | None = Field(default=None, alias="ADZUNA_APP_KEY")

    telegram_bot_token: str | None = Field(default=None, alias="TELEGRAM_BOT_TOKEN")
    telegram_chat_ids: str | None = Field(default=None, alias="TELEGRAM_CHAT_IDS")
    telegram_channel_link: str | None = Field(
        default=None,
        validation_alias=AliasChoices("TELEGRAM_CHANNEL_LINK", "Telegram_Channle_Link"),
    )
    telegram_jobs_per_message: int = Field(
        default=5,
        ge=4,
        le=5,
        alias="TELEGRAM_JOBS_PER_MESSAGE",
    )


@lru_cache
def get_settings() -> Settings:
    """Return cached settings instance."""

    return Settings()
