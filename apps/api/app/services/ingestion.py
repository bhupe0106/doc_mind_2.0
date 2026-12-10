"""Idempotent document ingestion: parse -> chunk -> embed -> index -> persist."""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone

from sqlalchemy import delete, func, select

from app.core.config import settings
from app.core.database import SessionLocal
from app.models.document import (
    Document,
    DocumentChunk,
    DocumentJob,
    EmbeddingPoint,
)
from app.models.enums import DocumentStatus, JobStatus
from app.rag.chunker import chunk_document
from app.rag.embeddings import embed_documents, sparse_encode
from app.rag.parser import ParseError, parse_document
from app.rag.vector_store import VectorRecord, get_vector_store
from app.services.storage import copy_to_temp, get_storage

logger = logging.getLogger("docmind.ingestion")


@dataclass
class IngestionReport:
    document_id: uuid.UUID
    status: str
    chunk_count: int = 0
    page_count: int = 0
    duration_ms: float = 0.0
    warnings: list[str] = field(default_factory=list)
    error: str | None = None


class _JobLogger:
    def __init__(self) -> None:
        self.lines: list[str] = []

    def add(self, message: str) -> None:
        stamp = datetime.now(timezone.utc).strftime("%H:%M:%S")
        self.lines.append(f"[{stamp}] {message}")
        logger.info("ingest: %s", message)

    def text(self) -> str:
        return "\n".join(self.lines)


async def process_document(document_id: uuid.UUID, job_id: uuid.UUID | None = None) -> IngestionReport:
    started = time.perf_counter()
    joblog = _JobLogger()
    report = IngestionReport(document_id=document_id, status="failed")

    async with SessionLocal() as session:
        document = await session.get(Document, document_id)
        if document is None:
            logger.warning("ingestion skipped: document %s no longer exists", document_id)
            return IngestionReport(document_id=document_id, status="missing")
        workspace_id = document.workspace_id
        user_id = document.uploaded_by
        storage_key = document.storage_key
        extension = document.extension
        document_name = document.name

        if job_id:
            job = await session.get(DocumentJob, job_id)
        else:
            job = (
                await session.execute(
                    select(DocumentJob)
                    .where(DocumentJob.document_id == document_id, DocumentJob.job_type == "ingest")
                    .order_by(DocumentJob.created_at.desc())
                    .limit(1)
                )
            ).scalar_one_or_none()
        if job is None:
            job = DocumentJob(document_id=document_id, workspace_id=workspace_id, job_type="ingest")
            session.add(job)
            await session.flush()

        if job.status == JobStatus.SUCCEEDED.value and document.status == DocumentStatus.INDEXED.value:
            return IngestionReport(document_id=document_id, status="already_indexed")

        job.status = JobStatus.RUNNING.value
        job.attempts += 1
        job.started_at = datetime.now(timezone.utc)
        job.error = None
        document.status = DocumentStatus.PROCESSING.value
        document.processing_started_at = datetime.now(timezone.utc)
        document.error_message = None
        await session.commit()

    def fail(message: str) -> None:
        logger.warning("ingestion failed for %s: %s", document_id, message)

    temp_path = None
    try:
        joblog.add(f"Starting ingestion for '{document_name}' ({extension})")
        joblog.add("Loading stored file")
        temp_path = await copy_to_temp(storage_key)

        joblog.add("Parsing document")
        parsed = await asyncio.wait_for(
            asyncio.to_thread(parse_document, temp_path, extension),
            timeout=settings.parser_timeout_seconds,
        )
        if parsed.warnings:
            for warning in parsed.warnings[:20]:
                joblog.add(f"Parser warning: {warning}")
        if parsed.has_ocr:
            joblog.add("OCR applied to scanned content")

        joblog.add("Splitting into chunks")
        chunks = chunk_document(
            parsed,
            chunk_size=settings.chunk_size,
            overlap=settings.chunk_overlap,
            max_chunks=settings.max_chunks_per_document,
        )
        if not chunks:
            raise ParseError("No meaningful text chunks could be produced from this document.")
        joblog.add(f"Created {len(chunks)} chunks")

        joblog.add("Generating dense and sparse embeddings")
        dense_vectors: list[list[float]] = []
        batch_size = 32
        for start in range(0, len(chunks), batch_size):
            batch = [chunk.content for chunk in chunks[start : start + batch_size]]
            vectors = await asyncio.to_thread(embed_documents, batch)
            dense_vectors.extend(vectors)
            joblog.add(f"Embedded {min(start + batch_size, len(chunks))}/{len(chunks)} chunks")
        if len(dense_vectors) != len(chunks):
            raise RuntimeError("Embedding count did not match chunk count.")

        dim = len(dense_vectors[0])
        vector_store = get_vector_store()
        await vector_store.ensure_ready(dim)
        job_id = job.id

        joblog.add("Indexing vectors")
        async with SessionLocal() as session:
            # Idempotent re-index: replace previous chunks/vectors atomically.
            await session.execute(delete(EmbeddingPoint).where(EmbeddingPoint.document_id == document_id))
            await session.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document_id))

            records: list[VectorRecord] = []
            for chunk, dense in zip(chunks, dense_vectors):
                row = DocumentChunk(
                    document_id=document_id,
                    workspace_id=workspace_id,
                    user_id=user_id,
                    document_name=document_name,
                    chunk_index=chunk.index,
                    page_number=chunk.page_number,
                    section=chunk.section,
                    content=chunk.content,
                    token_count=chunk.token_count,
                    char_start=chunk.char_start,
                    char_end=chunk.char_end,
                )
                session.add(row)
                await session.flush()
                records.append(
                    VectorRecord(
                        id=uuid.uuid4(),
                        chunk_id=row.id,
                        document_id=document_id,
                        workspace_id=workspace_id,
                        dense=dense,
                        sparse=sparse_encode(chunk.content),
                        text=chunk.content,
                    )
                )
            # The local store shares this transaction so chunks and vectors land
            # together and only one SQLite writer is ever active.
            if vector_store.name == "local":
                await vector_store.upsert(records, session=session)
            await session.commit()

        if vector_store.name != "local":
            await vector_store.upsert(records)

        async with SessionLocal() as session:
            document = await session.get(Document, document_id)
            if document is None:
                raise RuntimeError("Document was deleted during processing.")
            prompt_meta = dict(parsed.doc_metadata or {})
            prompt_meta.update(
                {
                    "parse_warnings": parsed.warnings[:20],
                    "has_ocr": parsed.has_ocr,
                    "chunk_size": settings.chunk_size,
                    "chunk_overlap": settings.chunk_overlap,
                    "embedding_model": settings.embedding_model,
                    "embedding_dim": dim,
                }
            )
            document.status = DocumentStatus.INDEXED.value
            document.page_count = parsed.page_count
            document.chunk_count = len(chunks)
            document.has_ocr = parsed.has_ocr
            document.doc_metadata = prompt_meta
            document.processing_finished_at = datetime.now(timezone.utc)
            document.error_message = None

            job = await session.get(DocumentJob, job_id)
            if job is not None:
                job.status = JobStatus.SUCCEEDED.value
                job.finished_at = datetime.now(timezone.utc)
                job.duration_ms = round((time.perf_counter() - started) * 1000, 1)
                job.log = "\n".join(
                    joblog.lines + [f"[done] Indexed {len(chunks)} chunks in {job.duration_ms:.0f} ms"]
                )
                job.error = None
            await session.commit()

        report.status = "indexed"
        report.chunk_count = len(chunks)
        report.page_count = parsed.page_count
        report.warnings = parsed.warnings
        report.duration_ms = round((time.perf_counter() - started) * 1000, 1)
        return report

    except asyncio.TimeoutError:
        message = f"Parsing exceeded the {settings.parser_timeout_seconds}s limit."
        await _mark_failed(document_id, job_id if job_id else None, message, joblog)
        report.error = message
        return report
    except Exception as exc:
        message = f"{type(exc).__name__}: {exc}"
        logger.exception("ingestion error for %s", document_id)
        await _mark_failed(document_id, job_id if job_id else None, message, joblog)
        report.error = message
        return report
    finally:
        if temp_path is not None and str(temp_path).startswith(str(settings.storage_root / "tmp")):
            try:
                temp_path.unlink(missing_ok=True)
            except OSError:
                pass


async def _mark_failed(
    document_id: uuid.UUID,
    job_id: uuid.UUID | None,
    message: str,
    joblog: _JobLogger,
) -> None:
    async with SessionLocal() as session:
        document = await session.get(Document, document_id)
        if document is not None:
            document.status = DocumentStatus.FAILED.value
            document.error_message = message[:2000]
            document.processing_finished_at = datetime.now(timezone.utc)
        job = await session.get(DocumentJob, job_id) if job_id else None
        if job is None:
            job = (
                await session.execute(
                    select(DocumentJob)
                    .where(DocumentJob.document_id == document_id, DocumentJob.job_type == "ingest")
                    .order_by(DocumentJob.created_at.desc())
                    .limit(1)
                )
            ).scalar_one_or_none()
        if job is not None:
            job.status = JobStatus.FAILED.value
            job.error = message[:2000]
            job.finished_at = datetime.now(timezone.utc)
            job.log = "\n".join(joblog.lines + [f"[failed] {message}"])
        await session.commit()


async def enqueue_ingestion(document_id: uuid.UUID, job_id: uuid.UUID) -> str:
    """Dispatch ingestion to Celery or the in-process runner. Returns a task ref."""
    if settings.ingest_mode == "celery":
        from app.workers.tasks import ingest_document_task

        async_result = ingest_document_task.delay(str(document_id), str(job_id))
        return str(async_result.id)
    task = asyncio.create_task(_run_inline(document_id, job_id))
    _background_tasks.add(task)
    task.add_done_callback(_background_tasks.discard)
    return "inline"


_background_tasks: set[asyncio.Task] = set()


async def _run_inline(document_id: uuid.UUID, job_id: uuid.UUID) -> None:
    # Yield control so the HTTP response is sent before heavy work begins.
    await asyncio.sleep(0.05)
    try:
        await process_document(document_id, job_id)
    except Exception:  # pragma: no cover - defensive
        logger.exception("inline ingestion crashed for %s", document_id)


async def document_storage_bytes(workspace_id: uuid.UUID | None = None, user_id: uuid.UUID | None = None) -> int:
    async with SessionLocal() as session:
        stmt = select(func.coalesce(func.sum(Document.size_bytes), 0))
        if workspace_id:
            stmt = stmt.where(Document.workspace_id == workspace_id)
        if user_id:
            stmt = stmt.where(Document.uploaded_by == user_id)
        return int((await session.execute(stmt)).scalar_one())


async def cleanup_document_resources(document_id: uuid.UUID, workspace_id: uuid.UUID, storage_key: str) -> dict:
    """Remove vectors and the stored object with bounded retries."""
    result = {"vectors": False, "storage": False, "attempts": 0, "error": None}
    vector_store = get_vector_store()
    storage = get_storage()
    for attempt in range(1, 4):
        result["attempts"] = attempt
        try:
            await vector_store.delete_document(document_id, workspace_id)
            result["vectors"] = True
        except Exception as exc:
            result["error"] = f"vector cleanup: {exc}"
        try:
            await storage.delete(storage_key)
            result["storage"] = True
        except Exception as exc:
            result["error"] = f"storage cleanup: {exc}"
        if result["vectors"] and result["storage"]:
            return result
        await asyncio.sleep(0.2 * attempt)
    return result
