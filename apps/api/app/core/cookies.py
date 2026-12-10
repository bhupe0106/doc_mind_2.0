"""Cookie helpers for refresh tokens (never exposed to JavaScript)."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import Response

from app.core.config import settings

REFRESH_COOKIE = "docmind_refresh"
REFRESH_COOKIE_PATH = f"{settings.api_v1_prefix}/auth"


def set_refresh_cookie(response: Response, raw_token: str, expires_at: datetime) -> None:
    from app.core.security import utc_aware

    max_age = max(0, int((utc_aware(expires_at) - datetime.now(timezone.utc)).total_seconds()))
    response.set_cookie(
        key=REFRESH_COOKIE,
        value=raw_token,
        max_age=max_age,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path=REFRESH_COOKIE_PATH,
        domain=settings.cookie_domain or None,
    )


def clear_refresh_cookie(response: Response) -> None:
    response.delete_cookie(
        key=REFRESH_COOKIE,
        path=REFRESH_COOKIE_PATH,
        domain=settings.cookie_domain or None,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
    )
