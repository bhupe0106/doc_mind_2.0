from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class SummarizeRequest(BaseModel):
    document_id: uuid.UUID
    kind: Literal["short", "detailed", "executive", "key_points", "action_items", "section_wise"] = "short"
    force_refresh: bool = False


class SummaryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    document_id: uuid.UUID
    kind: str
    content: str
    payload: dict
    provider: str
    model: str
    created_at: datetime


class CompareRequest(BaseModel):
    document_ids: list[uuid.UUID] = Field(min_length=2, max_length=6)
    focus: str | None = Field(default=None, max_length=500)


class ComparisonOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    document_ids: list[uuid.UUID]
    content: str
    payload: dict
    provider: str
    model: str
    created_at: datetime


class QuizRequest(BaseModel):
    document_id: uuid.UUID
    num_questions: int = Field(default=5, ge=3, le=20)
    difficulty: Literal["easy", "medium", "hard"] = "medium"
    types: list[Literal["multiple_choice", "true_false", "short_answer"]] = Field(
        default_factory=lambda: ["multiple_choice", "true_false", "short_answer"]
    )


class QuizItem(BaseModel):
    id: str
    type: str
    question: str
    options: list[str] = Field(default_factory=list)
    answer: str
    explanation: str = ""
    difficulty: str = "medium"
    source: str | None = None


class QuizOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    document_id: uuid.UUID
    difficulty: str
    items: list[dict]
    provider: str
    model: str
    created_at: datetime


class FlashcardRequest(BaseModel):
    document_id: uuid.UUID
    num_cards: int = Field(default=10, ge=3, le=30)


class FlashcardOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    document_id: uuid.UUID
    items: list[dict]
    provider: str
    model: str
    created_at: datetime


class ExtractionRequest(BaseModel):
    document_id: uuid.UUID
    schema_name: Literal["contacts", "invoice", "contract_clauses", "dates_amounts", "custom"] = "contacts"
    custom_fields: list[str] = Field(default_factory=list, max_length=25)


class ExtractionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    document_id: uuid.UUID
    schema_name: str
    data: dict
    provider: str
    model: str
    created_at: datetime
