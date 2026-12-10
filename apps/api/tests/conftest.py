"""Pytest fixtures for the DocMind API.

The whole suite runs against a dedicated SQLite file with deterministic hash
embeddings and the deterministic extractive LLM provider: no network access and
no external services are required. Every test starts from an empty schema.
"""

from __future__ import annotations

import asyncio
import os
import shutil
from pathlib import Path

import httpx
import pytest
import pytest_asyncio

ROOT = Path(__file__).resolve().parents[3]
TEST_DATA = ROOT / "data" / "tests"
DB_PATH = TEST_DATA / "suite.db"
STORAGE_PATH = TEST_DATA / "storage"

TEST_DATA.mkdir(parents=True, exist_ok=True)
shutil.rmtree(STORAGE_PATH, ignore_errors=True)
DB_PATH.unlink(missing_ok=True)

os.environ.update(
    {
        "APP_ENV": "development",
        "DEBUG": "false",
        "SECRET_KEY": "test-secret-key-not-for-production-0123456789abcdef",
        "DATABASE_URL": f"sqlite+aiosqlite:///{DB_PATH.as_posix()}",
        "STORAGE_LOCAL_PATH": str(STORAGE_PATH),
        "VECTOR_STORE": "local",
        "EMBEDDING_BACKEND": "hash",
        "EMBEDDING_DIM": "384",
        "ENABLE_RERANKER": "true",
        "RERANKER_BACKEND": "lexical",
        "LLM_PROVIDER": "extractive",
        "INGEST_MODE": "inline",
        "CACHE_ENABLED": "false",
        "RATE_LIMIT_PER_MINUTE": "100000",
        "REQUIRE_EMAIL_VERIFICATION": "false",
        "MAX_UPLOAD_SIZE_MB": "5",
    }
)

from app import models  # noqa: E402,F401  (register mappers)
from app.core import rate_limit  # noqa: E402
from app.core.config import settings  # noqa: E402
from app.core.database import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.rag.vector_store import reset_vector_store  # noqa: E402
from app.services import ingestion  # noqa: E402


@pytest_asyncio.fixture(autouse=True)
async def clean_state():
    """Recreate the schema and reset in-process singletons before every test."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    rate_limit._memory_limiter._hits.clear()
    reset_vector_store()
    settings.storage_root.mkdir(parents=True, exist_ok=True)
    yield

    pending = list(ingestion._background_tasks)
    for task in pending:
        if not task.done():
            task.cancel()
    if pending:
        await asyncio.gather(*pending, return_exceptions=True)


@pytest_asyncio.fixture
async def client():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as http:
        yield http


@pytest_asyncio.fixture
async def second_client():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as http:
        yield http


@pytest_asyncio.fixture
async def db_session():
    async with SessionLocal() as session:
        yield session
