"""HTTP middleware: request IDs, security headers, rate limiting, access logs."""

from __future__ import annotations

import logging
import time
import uuid

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from app.core.config import settings
from app.core.errors import RateLimitError
from app.core.rate_limit import enforce_rate_limit

logger = logging.getLogger("docmind.http")

SKIP_PATHS = ("/api/health", "/api/ready", "/api/docs", "/api/openapi.json", "/docs", "/openapi.json")
RATE_LIMIT_PATHS = ("/api/v1",)


class RequestContextMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        request_id = request.headers.get("x-request-id") or str(uuid.uuid4())
        request.state.request_id = request_id
        started = time.perf_counter()
        response = await call_next(request)
        elapsed = (time.perf_counter() - started) * 1000
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Response-Time-ms"] = f"{elapsed:.1f}"
        if request.url.path.startswith("/api/v1"):
            logger.info(
                "%s %s -> %s (%.1fms)",
                request.method,
                request.url.path,
                response.status_code,
                elapsed,
            )
        return response


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        response.headers.setdefault("Cross-Origin-Resource-Policy", "same-site")
        if settings.is_production:
            response.headers.setdefault(
                "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
            )
        return response


class RateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        path = request.url.path
        if request.method == "OPTIONS" or not path.startswith(RATE_LIMIT_PATHS):
            return await call_next(request)
        if not settings.rate_limit_per_minute:
            return await call_next(request)
        identifier = request.client.host if request.client else "unknown"
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            identifier = forwarded.split(",")[0].strip()
        try:
            await enforce_rate_limit(f"global:{identifier}", settings.rate_limit_per_minute)
        except RateLimitError as exc:
            return JSONResponse(
                status_code=429,
                content={
                    "error": {
                        "code": exc.code,
                        "message": exc.message,
                        "details": exc.details,
                        "request_id": getattr(request.state, "request_id", None),
                    }
                },
                headers={"Retry-After": str((exc.details or {}).get("retry_after_seconds", 60))},
            )
        return await call_next(request)
