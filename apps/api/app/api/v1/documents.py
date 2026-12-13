"""Document library endpoints."""

from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile, status
from fastapi.responses import FileResponse, RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import client_ip, get_current_user, get_workspace_access
from app.core.config import settings
from app.core.database import get_db
from app.core.errors import NotFoundError, ValidationError
from app.models.document import Document, DocumentChunk, DocumentJob
from app.models.enums import DocumentStatus, WorkspaceRole
from app.models.user import User
from app.schemas.common import MessageResponse, Page
from app.schemas.document import (
    ChunkOut,
    DocumentOut,
    DocumentQuota,
    DocumentUpdate,
    DocumentUploadResult,
    JobOut,
    PreviewUrl,
)
from app.services import documents as document_service
from app.services.storage import get_storage
from app.services.quotas import account_usage, quota_mutation, user_quota_mb
from app.services.usage import log_audit

router = APIRouter(prefix="/documents", tags=["Documents"])

MAX_FILES_PER_REQUEST = 20


@router.post("/upload", response_model=list[DocumentUploadResult], status_code=status.HTTP_201_CREATED)
async def upload_documents(
    request: Request,
    workspace_id: uuid.UUID = Form(...),
    files: list[UploadFile] = File(...),
    folder_id: uuid.UUID | None = Form(None),
    tags: str = Form(""),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> list[DocumentUploadResult]:
    await get_workspace_access(session, user, workspace_id, minimum_role=WorkspaceRole.EDITOR.value)
    if not files:
        raise ValidationError("At least one file is required.")
    if len(files) > MAX_FILES_PER_REQUEST:
        raise ValidationError(f"A maximum of {MAX_FILES_PER_REQUEST} files can be uploaded at once.")
    tag_list = [tag.strip()[:40] for tag in tags.split(",") if tag.strip()][:20]
    results: list[DocumentUploadResult] = []
    for upload in files:
        outcome = await document_service.store_upload(
            session,
            user=user,
            workspace_id=workspace_id,
            upload=upload,
            folder_id=folder_id,
            tags=tag_list,
            ip_address=client_ip(request),
        )
        results.append(
            DocumentUploadResult(
                document=DocumentOut.model_validate(outcome.document),
                duplicate=outcome.duplicate,
                job_id=outcome.job.id if outcome.job else None,
            )
        )
    return results


@router.get("", response_model=Page[DocumentOut])
async def list_documents(
    workspace_id: uuid.UUID,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    search: str | None = Query(None, max_length=200),
    status_filter: str | None = Query(None, alias="status"),
    extension: str | None = None,
    folder_id: uuid.UUID | None = None,
    tag: str | None = None,
    sort: str = Query("created_at", pattern="^(created_at|name|size|status)$"),
    order: str = Query("desc", pattern="^(asc|desc)$"),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> Page[DocumentOut]:
    await get_workspace_access(session, user, workspace_id)
    items, total = await document_service.list_documents(
        session,
        workspace_id=workspace_id,
        page=page,
        page_size=page_size,
        search=search,
        status=status_filter,
        extension=extension,
        folder_id=folder_id,
        tag=tag,
        sort=sort,
        order=order,
    )
    return Page.build([DocumentOut.model_validate(item) for item in items], total, page, page_size)


@router.get("/tags", response_model=list[str])
async def list_tags(
    workspace_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> list[str]:
    await get_workspace_access(session, user, workspace_id)
    rows = (
        await session.execute(select(Document.tags).where(Document.workspace_id == workspace_id))
    ).scalars().all()
    tags: set[str] = set()
    for values in rows:
        for value in values or []:
            if isinstance(value, str):
                tags.add(value)
    return sorted(tags)


@router.get("/quota", response_model=DocumentQuota)
async def document_quota(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> DocumentQuota:
    count, used = await account_usage(session, user.id)
    return DocumentQuota(
        max_file_bytes=settings.max_upload_bytes,
        max_documents=settings.max_documents_per_user,
        max_storage_bytes=user_quota_mb(user) * 1024 * 1024,
        used_documents=count,
        used_storage_bytes=used,
    )


@router.get("/{document_id}", response_model=DocumentOut)
async def get_document(
    document_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> DocumentOut:
    document = await session.get(Document, document_id)
    if document is None:
        raise NotFoundError("Document not found.")
    await get_workspace_access(session, user, document.workspace_id)
    return DocumentOut.model_validate(document)


@router.patch("/{document_id}", response_model=DocumentOut)
async def update_document(
    document_id: uuid.UUID,
    payload: DocumentUpdate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> DocumentOut:
    document = await session.get(Document, document_id)
    if document is None:
        raise NotFoundError("Document not found.")
    await get_workspace_access(session, user, document.workspace_id, minimum_role=WorkspaceRole.EDITOR.value)
    if payload.name is not None:
        new_name = payload.name.strip()
        if not new_name:
            raise ValidationError("Document name cannot be empty.")
        document.name = new_name[:255]
        for chunk in (
            await session.execute(
                select(DocumentChunk).where(DocumentChunk.document_id == document.id)
            )
        ).scalars():
            chunk.document_name = document.name
    if payload.tags is not None:
        document.tags = [tag.strip()[:40] for tag in payload.tags if tag.strip()][:20]
    if payload.folder_id is not None:
        document.folder_id = payload.folder_id
    await session.commit()
    await session.refresh(document)
    await log_audit(
        session,
        action="document.update",
        actor_id=user.id,
        workspace_id=document.workspace_id,
        target_type="document",
        target_id=str(document.id),
    )
    return DocumentOut.model_validate(document)


@router.delete("/{document_id}", response_model=MessageResponse)
async def delete_document(
    document_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> MessageResponse:
    async with quota_mutation(session):
        document = await session.get(Document, document_id)
        if document is None:
            raise NotFoundError("Document not found.")
        await get_workspace_access(
            session, user, document.workspace_id, minimum_role=WorkspaceRole.EDITOR.value
        )
        await document_service.delete_document(
            session, document=document, actor=user, ip_address=client_ip(request)
        )
    return MessageResponse(message="Document deleted.")


@router.post("/{document_id}/retry", response_model=JobOut)
async def retry_document(
    document_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> JobOut:
    document = await session.get(Document, document_id)
    if document is None:
        raise NotFoundError("Document not found.")
    await get_workspace_access(
        session, user, document.workspace_id, minimum_role=WorkspaceRole.EDITOR.value
    )
    job = await document_service.retry_document(session, document=document, actor=user)
    return JobOut.model_validate(job)


@router.get("/{document_id}/chunks", response_model=list[ChunkOut])
async def list_chunks(
    document_id: uuid.UUID,
    limit: int = Query(500, ge=1, le=2000),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> list[ChunkOut]:
    document = await session.get(Document, document_id)
    if document is None:
        raise NotFoundError("Document not found.")
    await get_workspace_access(session, user, document.workspace_id)
    rows = (
        await session.execute(
            select(DocumentChunk)
            .where(DocumentChunk.document_id == document_id)
            .order_by(DocumentChunk.chunk_index)
            .limit(limit)
        )
    ).scalars().all()
    return [ChunkOut.model_validate(row) for row in rows]


@router.get("/{document_id}/jobs", response_model=list[JobOut])
async def list_jobs(
    document_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> list[JobOut]:
    document = await session.get(Document, document_id)
    if document is None:
        raise NotFoundError("Document not found.")
    await get_workspace_access(session, user, document.workspace_id)
    rows = (
        await session.execute(
            select(DocumentJob)
            .where(DocumentJob.document_id == document_id)
            .order_by(DocumentJob.created_at.desc())
            .limit(20)
        )
    ).scalars().all()
    return [JobOut.model_validate(row) for row in rows]


@router.get("/{document_id}/preview-url", response_model=PreviewUrl)
async def preview_url(
    document_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> PreviewUrl:
    document = await session.get(Document, document_id)
    if document is None:
        raise NotFoundError("Document not found.")
    await get_workspace_access(session, user, document.workspace_id)
    url, expires = await document_service.download_url(document)
    return PreviewUrl(url=url, expires_in=expires)


@router.get("/{document_id}/file")
async def download_file(
    document_id: uuid.UUID,
    download: bool = False,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):  # type: ignore[no-untyped-def]
    document = await session.get(Document, document_id)
    if document is None:
        raise NotFoundError("Document not found.")
    await get_workspace_access(session, user, document.workspace_id)

    if settings.storage_provider == "s3":
        url, _ = await document_service.download_url(document)
        return RedirectResponse(url)

    storage = get_storage()
    path = storage.path_hint(document.storage_key)
    if not path or not Path(path).exists():
        raise NotFoundError("Stored file is missing.")
    disposition = "attachment" if download else "inline"
    filename = document.original_filename.replace('"', "")
    headers = {
        "Content-Disposition": f'{disposition}; filename="{filename}"',
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, max-age=60",
    }
    return FileResponse(path, media_type=document.mime_type, headers=headers)


@router.get("/{document_id}/suggested-questions", response_model=list[str])
async def suggested_questions(
    document_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> list[str]:
    document = await session.get(Document, document_id)
    if document is None:
        raise NotFoundError("Document not found.")
    await get_workspace_access(session, user, document.workspace_id)
    sections = (
        await session.execute(
            select(DocumentChunk.section)
            .where(DocumentChunk.document_id == document_id, DocumentChunk.section.is_not(None))
            .group_by(DocumentChunk.section)
            .limit(4)
        )
    ).scalars().all()
    questions = [
        f"Summarize '{document.name}'.",
        "What are the key findings or main points?",
        "List any dates, amounts, or deadlines mentioned.",
    ]
    for section in sections:
        if section:
            questions.append(f"What does the document say about {section}?")
    return questions[:6]
