from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


class CitationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    chunk_id: uuid.UUID | None
    document_id: uuid.UUID | None
    document_name: str
    page_number: int | None
    section: str | None
    quote: str
    score: float
    rank: int


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    conversation_id: uuid.UUID
    role: str
    content: str
    provider: str | None
    model: str | None
    prompt_tokens: int
    completion_tokens: int
    latency_ms: float | None
    retrieval_latency_ms: float | None
    generation_latency_ms: float | None
    rewritten_query: str | None
    retrieval_meta: dict
    grounded: bool
    is_error: bool
    created_at: datetime
    citations: list[CitationOut] = Field(default_factory=list)
    feedback: int | None = None


class ConversationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    title: str
    document_ids: list[uuid.UUID]
    provider: str | None
    model: str | None
    is_archived: bool
    message_count: int
    created_at: datetime
    updated_at: datetime


class ConversationDetail(ConversationOut):
    messages: list[MessageOut] = Field(default_factory=list)


class ConversationCreate(BaseModel):
    workspace_id: uuid.UUID
    title: str | None = Field(default=None, max_length=200)
    document_ids: list[uuid.UUID] = Field(default_factory=list)


class ConversationUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    document_ids: list[uuid.UUID] | None = None
    is_archived: bool | None = None


class ChatRequest(BaseModel):
    content: str = Field(min_length=1, max_length=8000)
    document_ids: list[uuid.UUID] | None = None
    regenerate: bool = False

    @field_validator("content")
    @classmethod
    def _strip(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Message cannot be empty.")
        return cleaned


class FeedbackRequest(BaseModel):
    rating: int = Field(ge=-1, le=1)
    comment: str | None = Field(default=None, max_length=2000)

    @field_validator("rating")
    @classmethod
    def _valid_rating(cls, value: int) -> int:
        if value not in (-1, 1):
            raise ValueError("Rating must be 1 or -1.")
        return value
