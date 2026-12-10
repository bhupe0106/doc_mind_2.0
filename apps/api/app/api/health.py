"""Health and readiness endpoints."""

from __future__ import annotations

import time
from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.providers import provider_status

router = APIRouter(tags=["Health"])
STARTED_AT = time.time()


@router.get("/health")
async def health() -> dict:
    return {
        "status": "ok",
        "app": settings.app_name,
        "version": "2.0.0",
        "environment": settings.app_env,
        "uptime_seconds": round(time.time() - STARTED_AT, 1),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@router.get("/ready")
async def ready(session: AsyncSession = Depends(get_db)):  # type: ignore[no-untyped-def]
    checks: dict[str, dict] = {}
    database_ok = False
    try:
        await session.execute(text("SELECT 1"))
        database_ok = True
        checks["database"] = {"status": "ok"}
    except Exception as exc:
        checks["database"] = {"status": "error", "error": str(exc)[:200]}

    checks["vector_store"] = {"status": "ok", "backend": settings.vector_store}
    status = provider_status()
    checks["llm_provider"] = {
        "status": "ok" if status["configured"] else "not_configured",
        "provider": status["provider"],
        "model": status["model"],
        "generative": status["generative"],
    }
    checks["storage"] = {"status": "ok", "backend": settings.storage_provider}
    checks["ingestion"] = {"status": "ok", "mode": settings.ingest_mode}

    healthy = database_ok
    payload = {"status": "ready" if healthy else "not_ready", "checks": checks}
    return JSONResponse(status_code=200 if healthy else 503, content=payload)
