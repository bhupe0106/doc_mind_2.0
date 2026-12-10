"""Celery application and ingestion tasks (production profile)."""

from __future__ import annotations

import asyncio
import logging

from celery import Celery

from app.core.config import settings

logger = logging.getLogger("docmind.workers")

celery_app = Celery(
    "docmind",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
)
celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    worker_concurrency=settings.worker_concurrency,
    broker_connection_retry_on_startup=True,
    task_soft_time_limit=settings.parser_timeout_seconds + 120,
    task_time_limit=settings.parser_timeout_seconds + 240,
)


@celery_app.task(name="docmind.ingest_document", bind=True, max_retries=2, default_retry_delay=10)
def ingest_document_task(self, document_id: str, job_id: str) -> dict:  # type: ignore[no-untyped-def]
    import uuid

    from app.services.ingestion import process_document

    report = asyncio.run(process_document(uuid.UUID(document_id), uuid.UUID(job_id)))
    if report.status == "failed" and self.request.retries < self.max_retries:
        raise self.retry(exc=RuntimeError(report.error or "ingestion failed"))
    return {"status": report.status, "chunks": report.chunk_count, "error": report.error}


@celery_app.task(name="docmind.cleanup_document")
def cleanup_document_task(document_id: str, workspace_id: str, storage_key: str) -> dict:
    import uuid

    from app.services.ingestion import cleanup_document_resources

    return asyncio.run(
        cleanup_document_resources(
            uuid.UUID(document_id), uuid.UUID(workspace_id), storage_key
        )
    )
