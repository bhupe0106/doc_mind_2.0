"""Summaries, comparisons and AI Studio endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_workspace_access
from app.core.database import get_db
from app.core.errors import NotFoundError
from app.core.rate_limit import enforce_rate_limit
from app.models.document import Document
from app.models.enums import WorkspaceRole
from app.models.studio import Comparison, Extraction, Flashcard, Quiz, Summary
from app.models.user import User
from app.providers import get_provider
from app.schemas.common import MessageResponse
from app.schemas.studio import (
    CompareRequest,
    ComparisonOut,
    ExtractionOut,
    ExtractionRequest,
    FlashcardOut,
    FlashcardRequest,
    QuizOut,
    QuizRequest,
    SummarizeRequest,
    SummaryOut,
)
from app.services import studio as studio_service

summaries_router = APIRouter(prefix="/summaries", tags=["Summaries"])
comparison_router = APIRouter(prefix="/comparisons", tags=["Comparison"])
studio_router = APIRouter(prefix="/studio", tags=["AI Studio"])


async def _document_workspace(
    session: AsyncSession, user: User, document_id: uuid.UUID, *, edit: bool = True
) -> Document:
    document = await session.get(Document, document_id)
    if document is None:
        raise NotFoundError("Document not found.")
    await get_workspace_access(
        session,
        user,
        document.workspace_id,
        minimum_role=WorkspaceRole.EDITOR.value if edit else WorkspaceRole.VIEWER.value,
    )
    return document


@summaries_router.post("", response_model=SummaryOut, status_code=status.HTTP_201_CREATED)
async def create_summary(
    payload: SummarizeRequest,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> SummaryOut:
    document = await _document_workspace(session, user, payload.document_id)
    await enforce_rate_limit(f"summary:{user.id}", 20)
    summary = await studio_service.generate_summary(
        session,
        user=user,
        document_id=document.id,
        workspace_id=document.workspace_id,
        kind=payload.kind,
        provider=get_provider(),
        force_refresh=payload.force_refresh,
    )
    return SummaryOut.model_validate(summary)


@summaries_router.get("", response_model=list[SummaryOut])
async def list_summaries(
    document_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> list[SummaryOut]:
    document = await _document_workspace(session, user, document_id, edit=False)
    rows = (
        await session.execute(
            select(Summary)
            .where(Summary.document_id == document.id)
            .order_by(Summary.created_at.desc())
            .limit(50)
        )
    ).scalars().all()
    return [SummaryOut.model_validate(row) for row in rows]


@summaries_router.get("/{summary_id}", response_model=SummaryOut)
async def get_summary(
    summary_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> SummaryOut:
    summary = await session.get(Summary, summary_id)
    if summary is None:
        raise NotFoundError("Summary not found.")
    await get_workspace_access(session, user, summary.workspace_id)
    return SummaryOut.model_validate(summary)


@comparison_router.post("", response_model=ComparisonOut, status_code=status.HTTP_201_CREATED)
async def create_comparison(
    payload: CompareRequest,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> ComparisonOut:
    if len(set(payload.document_ids)) < 2:
        raise NotFoundError("Select at least two different documents.")
    documents = [
        await _document_workspace(session, user, document_id) for document_id in payload.document_ids
    ]
    workspace_ids = {document.workspace_id for document in documents}
    if len(workspace_ids) != 1:
        raise NotFoundError("All documents must belong to the same workspace.")
    await enforce_rate_limit(f"compare:{user.id}", 10)
    comparison = await studio_service.compare_documents(
        session,
        user=user,
        workspace_id=documents[0].workspace_id,
        document_ids=payload.document_ids,
        focus=payload.focus,
        provider=get_provider(),
    )
    return ComparisonOut.model_validate(comparison)


@comparison_router.get("", response_model=list[ComparisonOut])
async def list_comparisons(
    workspace_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> list[ComparisonOut]:
    await get_workspace_access(session, user, workspace_id)
    rows = (
        await session.execute(
            select(Comparison)
            .where(Comparison.workspace_id == workspace_id, Comparison.user_id == user.id)
            .order_by(Comparison.created_at.desc())
            .limit(50)
        )
    ).scalars().all()
    return [ComparisonOut.model_validate(row) for row in rows]


@comparison_router.get("/{comparison_id}", response_model=ComparisonOut)
async def get_comparison(
    comparison_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> ComparisonOut:
    comparison = await session.get(Comparison, comparison_id)
    if comparison is None:
        raise NotFoundError("Comparison not found.")
    await get_workspace_access(session, user, comparison.workspace_id)
    return ComparisonOut.model_validate(comparison)


@studio_router.post("/quizzes", response_model=QuizOut, status_code=status.HTTP_201_CREATED)
async def create_quiz(
    payload: QuizRequest,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> QuizOut:
    document = await _document_workspace(session, user, payload.document_id)
    await enforce_rate_limit(f"quiz:{user.id}", 15)
    quiz = await studio_service.generate_quiz(
        session,
        user=user,
        document_id=document.id,
        workspace_id=document.workspace_id,
        num_questions=payload.num_questions,
        difficulty=payload.difficulty,
        types=payload.types,
        provider=get_provider(),
    )
    return QuizOut.model_validate(quiz)


@studio_router.get("/quizzes", response_model=list[QuizOut])
async def list_quizzes(
    document_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> list[QuizOut]:
    document = await _document_workspace(session, user, document_id, edit=False)
    rows = (
        await session.execute(
            select(Quiz).where(Quiz.document_id == document.id).order_by(Quiz.created_at.desc()).limit(30)
        )
    ).scalars().all()
    return [QuizOut.model_validate(row) for row in rows]


@studio_router.post("/flashcards", response_model=FlashcardOut, status_code=status.HTTP_201_CREATED)
async def create_flashcards(
    payload: FlashcardRequest,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> FlashcardOut:
    document = await _document_workspace(session, user, payload.document_id)
    await enforce_rate_limit(f"flashcards:{user.id}", 15)
    flashcard = await studio_service.generate_flashcards(
        session,
        user=user,
        document_id=document.id,
        workspace_id=document.workspace_id,
        num_cards=payload.num_cards,
        provider=get_provider(),
    )
    return FlashcardOut.model_validate(flashcard)


@studio_router.get("/flashcards", response_model=list[FlashcardOut])
async def list_flashcards(
    document_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> list[FlashcardOut]:
    document = await _document_workspace(session, user, document_id, edit=False)
    rows = (
        await session.execute(
            select(Flashcard)
            .where(Flashcard.document_id == document.id)
            .order_by(Flashcard.created_at.desc())
            .limit(30)
        )
    ).scalars().all()
    return [FlashcardOut.model_validate(row) for row in rows]


@studio_router.post("/extractions", response_model=ExtractionOut, status_code=status.HTTP_201_CREATED)
async def create_extraction(
    payload: ExtractionRequest,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> ExtractionOut:
    document = await _document_workspace(session, user, payload.document_id)
    await enforce_rate_limit(f"extract:{user.id}", 15)
    extraction = await studio_service.extract_information(
        session,
        user=user,
        document_id=document.id,
        workspace_id=document.workspace_id,
        schema_name=payload.schema_name,
        custom_fields=payload.custom_fields,
        provider=get_provider(),
    )
    return ExtractionOut.model_validate(extraction)


@studio_router.get("/extractions", response_model=list[ExtractionOut])
async def list_extractions(
    document_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> list[ExtractionOut]:
    document = await _document_workspace(session, user, document_id, edit=False)
    rows = (
        await session.execute(
            select(Extraction)
            .where(Extraction.document_id == document.id)
            .order_by(Extraction.created_at.desc())
            .limit(30)
        )
    ).scalars().all()
    return [ExtractionOut.model_validate(row) for row in rows]
