from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    folder_id: uuid.UUID | None
    uploaded_by: uuid.UUID
    name: str
    original_filename: str
    mime_type: str
    extension: str
    size_bytes: int
    checksum_sha256: str
    status: str
    page_count: int
    chunk_count: int
    error_message: str | None
    tags: list[str]
    doc_metadata: dict
    has_ocr: bool
    processing_started_at: datetime | None
    processing_finished_at: datetime | None
    created_at: datetime
    updated_at: datetime


class DocumentUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    folder_id: uuid.UUID | None = None
    tags: list[str] | None = None


class DocumentUploadResult(BaseModel):
    document: DocumentOut
    duplicate: bool = False
    job_id: uuid.UUID | None = None


class ChunkOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    chunk_index: int
    page_number: int | None
    section: str | None
    content: str
    token_count: int


class JobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    document_id: uuid.UUID
    job_type: str
    status: str
    attempts: int
    error: str | None
    log: str
    duration_ms: float | None
    started_at: datetime | None
    finished_at: datetime | None
    created_at: datetime


class PreviewUrl(BaseModel):
    url: str
    expires_in: int


class DocumentQuota(BaseModel):
    max_file_bytes: int
    max_documents: int
    max_storage_bytes: int
    used_documents: int
    used_storage_bytes: int
