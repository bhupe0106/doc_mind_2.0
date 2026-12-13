"""Document upload, validation, listing and deletion services."""

from __future__ import annotations

import logging
import mimetypes
import re
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone

from fastapi import UploadFile
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.errors import (
    ConflictError,
    NotFoundError,
    PayloadTooLargeError,
    ProviderError,
    UnsupportedMediaTypeError,
    ValidationError,
)
from app.models.document import Document, DocumentJob
from app.models.enums import DocumentStatus, JobStatus
from app.models.user import User
from app.services.ingestion import cleanup_document_resources, enqueue_ingestion
from app.services.quotas import account_usage, application_usage, quota_mutation, user_quota_mb
from app.services.storage import build_storage_key, checksum_of, get_storage
from app.services.usage import log_audit, log_usage

logger = logging.getLogger("docmind.documents")

MIME_BY_EXTENSION = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "txt": "text/plain",
    "csv": "text/csv",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
}

MAGIC_PREFIXES: dict[str, tuple[bytes, ...]] = {
    "pdf": (b"%PDF",),
    "png": (b"\x89PNG\r\n\x1a\n",),
    "jpg": (b"\xff\xd8\xff",),
    "jpeg": (b"\xff\xd8\xff",),
    "docx": (b"PK\x03\x04",),
    "xlsx": (b"PK\x03\x04",),
}

SAFE_NAME_RE = re.compile(r"[^\w\s.\-()]+", re.UNICODE)


@dataclass
class UploadOutcome:
    document: Document
    job: DocumentJob | None
    duplicate: bool


def sanitize_filename(filename: str) -> tuple[str, str]:
    base = (filename or "").replace("\\", "/").split("/")[-1]
    base = SAFE_NAME_RE.sub("_", base).strip(" .")
    if not base:
        raise ValidationError("A file name is required.")
    if ".." in base:
        raise ValidationError("Invalid file name.")
    extension = base.rsplit(".", 1)[-1].lower() if "." in base else ""
    if not extension:
        raise UnsupportedMediaTypeError("Files must have an extension.")
    if extension not in settings.allowed_extension_set:
        raise UnsupportedMediaTypeError(
            f"Unsupported file type '.{extension}'. Allowed: {sorted(settings.allowed_extension_set)}."
        )
    display = base[:255]
    return display, extension


def validate_magic(extension: str, head: bytes) -> None:
    prefixes = MAGIC_PREFIXES.get(extension)
    if prefixes and not any(head.startswith(prefix) for prefix in prefixes):
        raise UnsupportedMediaTypeError(
            f"File content does not match the expected '{extension}' format."
        )


async def _read_upload(upload: UploadFile) -> bytes:
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await upload.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > settings.max_upload_bytes:
            raise PayloadTooLargeError(
                f"File exceeds the {settings.max_upload_size_mb} MB upload limit."
            )
        chunks.append(chunk)
    data = b"".join(chunks)
    if not data:
        raise ValidationError("The uploaded file is empty.")
    return data


async def store_upload(
    session: AsyncSession,
    *,
    user: User,
    workspace_id: uuid.UUID,
    upload: UploadFile,
    folder_id: uuid.UUID | None = None,
    tags: list[str] | None = None,
    ip_address: str | None = None,
) -> UploadOutcome:
    filename, extension = sanitize_filename(upload.filename or "")
    data = await _read_upload(upload)
    validate_magic(extension, data[:16])
    checksum = checksum_of(data)

    # Reserve the bytes in SQL before writing any object. An in-flight upload
    # counts toward every quota, even if the process stops before storage.save.
    async with quota_mutation(session):
        existing = (
            await session.execute(
                select(Document).where(
                    Document.workspace_id == workspace_id,
                    Document.checksum_sha256 == checksum,
                )
            )
        ).scalars().first()
        if existing is not None:
            if existing.status == DocumentStatus.UPLOADING.value:
                raise ConflictError("An identical file is already uploading. Try again shortly.", code="duplicate_uploading")
            if existing.status == DocumentStatus.FAILED.value:
                raise ConflictError("An identical document already exists. Retry or delete it first.", code="duplicate_failed")
            await session.commit()
            return UploadOutcome(document=existing, job=None, duplicate=True)

        count, used = await account_usage(session, user.id)
        if count >= settings.max_documents_per_user:
            raise PayloadTooLargeError(
                f"You can store at most {settings.max_documents_per_user} documents across all workspaces. Delete a document to upload another.",
                code="document_limit_exceeded",
            )
        quota_mb = user_quota_mb(user)
        if used + len(data) > quota_mb * 1024 * 1024:
            raise PayloadTooLargeError(
                f"Your {quota_mb} MB storage quota would be exceeded. Delete documents to free space.",
                code="user_storage_limit_exceeded",
            )
        if await application_usage(session) + len(data) > settings.max_total_storage_bytes:
            raise PayloadTooLargeError(
                "DocMind has reached its application storage limit. Please try again after space is freed.",
                code="application_storage_limit_exceeded",
            )

        document_id = uuid.uuid4()
        storage_key = build_storage_key(workspace_id, document_id, extension)
        mime_type = MIME_BY_EXTENSION.get(extension) or mimetypes.guess_type(filename)[0] or "application/octet-stream"
        document = Document(
            id=document_id,
            workspace_id=workspace_id,
            folder_id=folder_id,
            uploaded_by=user.id,
            name=filename,
            original_filename=filename,
            storage_key=storage_key,
            mime_type=mime_type,
            extension=extension,
            size_bytes=len(data),
            checksum_sha256=checksum,
            status=DocumentStatus.UPLOADING.value,
            tags=tags or [],
            doc_metadata={},
        )
        session.add(document)
        await session.commit()

    storage = None
    try:
        storage = get_storage()
        await storage.save(storage_key, data)
    except Exception as exc:
        logger.exception("Upload storage failed for document %s", document_id)
        try:
            if storage is not None:
                await storage.delete(storage_key)
        except Exception:
            # Retain the reservation if a possibly created object cannot be
            # removed. The failed document remains visible and deletable.
            document.status = DocumentStatus.FAILED.value
            document.error_message = "Upload failed; delete this document to retry cleanup."
        else:
            await session.delete(document)
        await session.commit()
        raise ProviderError("Could not store the document. Please try again.", code="storage_upload_failed") from exc

    document.status = DocumentStatus.PENDING.value
    job = DocumentJob(
        document_id=document_id,
        workspace_id=workspace_id,
        job_type="ingest",
        status=JobStatus.PENDING.value,
    )
    session.add(job)
    await session.commit()
    await session.refresh(document)
    await session.refresh(job)

    await log_audit(
        session,
        action="document.upload",
        actor_id=user.id,
        workspace_id=workspace_id,
        target_type="document",
        target_id=str(document.id),
        ip_address=ip_address,
        detail={"name": filename, "size": len(data), "checksum": checksum[:12]},
    )
    await log_usage(
        session,
        kind="document_upload",
        user_id=user.id,
        workspace_id=workspace_id,
        success=True,
        detail={"extension": extension, "size_bytes": len(data)},
    )

    # Dispatch only after every request-owned write is committed. The inline
    # ingestion runner then becomes the sole writer, avoiding SQLite lock
    # contention between the request session and the background job.
    task_ref = await enqueue_ingestion(document.id, job.id)
    job.task_id = task_ref
    await session.commit()
    return UploadOutcome(document=document, job=job, duplicate=False)


async def list_documents(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    page: int,
    page_size: int,
    search: str | None = None,
    status: str | None = None,
    extension: str | None = None,
    folder_id: uuid.UUID | None = None,
    tag: str | None = None,
    sort: str = "created_at",
    order: str = "desc",
) -> tuple[list[Document], int]:
    conditions = [Document.workspace_id == workspace_id]
    if search:
        pattern = f"%{search.strip().lower()}%"
        conditions.append(or_(func.lower(Document.name).like(pattern), func.lower(Document.original_filename).like(pattern)))
    if status:
        conditions.append(Document.status == status)
    if extension:
        conditions.append(Document.extension == extension.lower().lstrip("."))
    if folder_id:
        conditions.append(Document.folder_id == folder_id)
    if tag:
        conditions.append(Document.tags.contains([tag]))

    sort_column = {
        "created_at": Document.created_at,
        "name": Document.name,
        "size": Document.size_bytes,
        "status": Document.status,
    }.get(sort, Document.created_at)
    if order == "asc":
        order_by = sort_column.asc()
    else:
        order_by = sort_column.desc()

    total = int(
        (
            await session.execute(
                select(func.count(Document.id)).where(*conditions)
            )
        ).scalar_one()
    )
    rows = (
        await session.execute(
            select(Document)
            .where(*conditions)
            .order_by(order_by)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).scalars().all()
    return list(rows), total


async def get_document(session: AsyncSession, document_id: uuid.UUID, workspace_id: uuid.UUID) -> Document:
    document = (
        await session.execute(
            select(Document).where(Document.id == document_id, Document.workspace_id == workspace_id)
        )
    ).scalar_one_or_none()
    if document is None:
        raise NotFoundError("Document not found.")
    return document


async def delete_document(
    session: AsyncSession,
    *,
    document: Document,
    actor: User,
    ip_address: str | None = None,
) -> dict:
    if document.status == DocumentStatus.UPLOADING.value:
        raise ConflictError("This document is still uploading. Try again shortly.", code="upload_in_progress")
    cleanup = await cleanup_document_resources(
        document.id, document.workspace_id, document.storage_key
    )
    if not (cleanup["vectors"] and cleanup["storage"]):
        # Do not release quota if the object could still exist in storage.
        raise ConflictError("Document cleanup could not finish. Please retry deletion.", code="document_cleanup_failed")
    document_name = document.name
    workspace_id = document.workspace_id
    document_id = document.id
    await session.delete(document)
    await session.commit()

    await log_audit(
        session,
        action="document.delete",
        actor_id=actor.id,
        workspace_id=workspace_id,
        target_type="document",
        target_id=str(document_id),
        ip_address=ip_address,
        detail={"name": document_name, "cleanup": cleanup},
    )
    return {"deleted": True, "cleanup": cleanup}


async def retry_document(
    session: AsyncSession,
    *,
    document: Document,
    actor: User,
) -> DocumentJob:
    if document.status == DocumentStatus.UPLOADING.value:
        raise ConflictError("This document is still uploading. Try again shortly.", code="upload_in_progress")
    document.status = DocumentStatus.PENDING.value
    document.error_message = None
    job = DocumentJob(
        document_id=document.id,
        workspace_id=document.workspace_id,
        job_type="ingest",
        status=JobStatus.PENDING.value,
    )
    session.add(job)
    await session.commit()
    await session.refresh(job)
    task_ref = await enqueue_ingestion(document.id, job.id)
    job.task_id = task_ref
    await session.commit()
    await log_audit(
        session,
        action="document.retry",
        actor_id=actor.id,
        workspace_id=document.workspace_id,
        target_type="document",
        target_id=str(document.id),
    )
    return job


async def download_url(document: Document) -> tuple[str, int]:
    if settings.storage_provider == "local":
        return f"{settings.api_v1_prefix}/documents/{document.id}/file", 0
    from app.services.storage import S3Storage

    storage = get_storage()
    if isinstance(storage, S3Storage):
        return storage.presigned_url(document.storage_key, 900), 900
    return "", 0


def now_utc() -> datetime:
    return datetime.now(timezone.utc)
