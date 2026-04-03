"""Admin API key validation."""

from fastapi import Header, HTTPException, status

from app.core.config import get_settings


async def require_admin_key(x_admin_key: str | None = Header(default=None)) -> None:
    """
    Reject requests when X-Admin-Key is missing or does not match ADMIN_API_KEY.
    """

    expected = get_settings().admin_api_key
    if not x_admin_key or x_admin_key != expected:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing X-Admin-Key",
        )
