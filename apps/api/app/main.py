"""DocMind AI 2.0 — FastAPI application entrypoint."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.health import router as health_router
from app.api.v1 import api_router
from app.core.config import settings
from app.core.database import init_db_schema
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging
from app.middleware import (
    RateLimitMiddleware,
    RequestContextMiddleware,
    SecurityHeadersMiddleware,
)

logger = logging.getLogger("docmind.main")

configure_logging("DEBUG" if settings.debug and not settings.is_production else "INFO")


@asynccontextmanager
async def lifespan(app: FastAPI):  # type: ignore[no-untyped-def]
    settings.storage_root.mkdir(parents=True, exist_ok=True)
    if settings.app_env != "production":
        await init_db_schema()
        logger.info("Development schema ensured at %s", settings.database_url)
    else:
        logger.info("Production mode: run `alembic upgrade head` before starting the API")
    logger.info(
        "DocMind API ready | env=%s vector_store=%s llm=%s ingestion=%s",
        settings.app_env,
        settings.vector_store,
        settings.llm_provider,
        settings.ingest_mode,
    )
    yield


app = FastAPI(
    title="DocMind AI 2.0",
    description=(
        "Enterprise document intelligence API with hybrid retrieval, grounded citations "
        "and streaming answers. All protected endpoints require a workspace-scoped bearer token."
    ),
    version="2.0.0",
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    openapi_url="/api/openapi.json",
    lifespan=lifespan,
    swagger_ui_parameters={"persistAuthorization": True},
)

app.add_middleware(RequestContextMiddleware)
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(RateLimitMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Requested-With", "X-Request-ID"],
    expose_headers=["X-Request-ID", "Content-Disposition", "X-Dev-Verification-Token"],
    max_age=600,
)

register_exception_handlers(app)
app.include_router(health_router, prefix="/api")
app.include_router(api_router, prefix=settings.api_v1_prefix)


@app.get("/", include_in_schema=False)
async def root() -> dict:
    return {
        "name": settings.app_name,
        "version": "2.0.0",
        "docs": "/api/docs",
        "health": "/api/health",
        "api": settings.api_v1_prefix,
    }
