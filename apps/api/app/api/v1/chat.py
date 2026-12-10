"""Conversations, streaming chat, feedback and export."""

from __future__ import annotations

import json
import logging
import uuid
from typing import AsyncIterator

from fastapi import APIRouter, Depends, Query, Request, Response, status
from fastapi.responses import PlainTextResponse, StreamingResponse
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import client_ip, get_current_user, get_workspace_access
from app.core.database import get_db
from app.core.errors import ForbiddenError, NotFoundError
from app.core.rate_limit import enforce_rate_limit
from app.models.chat import Citation, Conversation, Message
from app.models.document import Document, DocumentChunk
from app.models.enums import MessageRole, WorkspaceRole
from app.models.ops import UserFeedback
from app.models.user import User
from app.providers import get_provider, provider_status
from app.rag.pipeline import stream_chat
from app.schemas.chat import (
    ChatRequest,
    CitationOut,
    ConversationCreate,
    ConversationDetail,
    ConversationOut,
    ConversationUpdate,
    FeedbackRequest,
    MessageOut,
)
from app.schemas.common import MessageResponse
from app.services.usage import log_audit

logger = logging.getLogger("docmind.chat.routes")
router = APIRouter(tags=["Chat"])


async def _get_conversation(
    session: AsyncSession, conversation_id: uuid.UUID, user: User, *, edit: bool = False
) -> Conversation:
    conversation = await session.get(Conversation, conversation_id)
    if conversation is None:
        raise NotFoundError("Conversation not found.")
    if conversation.user_id != user.id:
        # Conversations are private to their creator; do not leak their existence.
        raise NotFoundError("Conversation not found.")
    await get_workspace_access(
        session,
        user,
        conversation.workspace_id,
        minimum_role=WorkspaceRole.EDITOR.value if edit else WorkspaceRole.VIEWER.value,
    )
    return conversation


async def _messages_with_meta(
    session: AsyncSession, conversation_id: uuid.UUID, user_id: uuid.UUID
) -> list[MessageOut]:
    messages = (
        await session.execute(
            select(Message)
            .where(Message.conversation_id == conversation_id)
            .order_by(Message.created_at)
        )
    ).scalars().all()
    if not messages:
        return []
    citations = (
        await session.execute(
            select(Citation)
            .where(Citation.message_id.in_([m.id for m in messages]))
            .order_by(Citation.rank)
        )
    ).scalars().all()
    by_message: dict[uuid.UUID, list[CitationOut]] = {}
    for citation in citations:
        by_message.setdefault(citation.message_id, []).append(CitationOut.model_validate(citation))
    feedback = (
        await session.execute(
            select(UserFeedback).where(
                UserFeedback.user_id == user_id,
                UserFeedback.message_id.in_([m.id for m in messages]),
            )
        )
    ).scalars().all()
    feedback_map = {row.message_id: row.rating for row in feedback}
    output: list[MessageOut] = []
    for message in messages:
        payload = MessageOut.model_validate(message)
        payload.citations = by_message.get(message.id, [])
        payload.feedback = feedback_map.get(message.id)
        output.append(payload)
    return output


@router.get("/conversations", response_model=list[ConversationOut])
async def list_conversations(
    workspace_id: uuid.UUID,
    archived: bool = False,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> list[ConversationOut]:
    await get_workspace_access(session, user, workspace_id)
    rows = (
        await session.execute(
            select(Conversation)
            .where(
                Conversation.workspace_id == workspace_id,
                Conversation.user_id == user.id,
                Conversation.is_archived == archived,
            )
            .order_by(desc(Conversation.updated_at))
            .limit(200)
        )
    ).scalars().all()
    return [ConversationOut.model_validate(row) for row in rows]


@router.post("/conversations", response_model=ConversationOut, status_code=status.HTTP_201_CREATED)
async def create_conversation(
    payload: ConversationCreate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> ConversationOut:
    await get_workspace_access(
        session, user, payload.workspace_id, minimum_role=WorkspaceRole.EDITOR.value
    )
    if payload.document_ids:
        allowed = set(
            (
                await session.execute(
                    select(Document.id).where(
                        Document.workspace_id == payload.workspace_id,
                        Document.id.in_(payload.document_ids),
                    )
                )
            ).scalars().all()
        )
        if len(allowed) != len(set(payload.document_ids)):
            raise NotFoundError("One or more selected documents are not in this workspace.")
    conversation = Conversation(
        workspace_id=payload.workspace_id,
        user_id=user.id,
        title=payload.title or "New conversation",
        document_ids=[str(doc_id) for doc_id in payload.document_ids],
    )
    session.add(conversation)
    await session.commit()
    await session.refresh(conversation)
    return ConversationOut.model_validate(conversation)


@router.get("/conversations/suggestions", response_model=list[str])
async def conversation_suggestions(
    workspace_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> list[str]:
    await get_workspace_access(session, user, workspace_id)
    names = (
        await session.execute(
            select(Document.name)
            .where(Document.workspace_id == workspace_id, Document.status == "indexed")
            .order_by(desc(Document.created_at))
            .limit(3)
        )
    ).scalars().all()
    suggestions = ["What are the key points across my documents?"]
    for name in names:
        suggestions.append(f"Summarize '{name}'.")
    suggestions.append("Which documents mention deadlines or payment terms?")
    return suggestions[:5]


@router.get("/conversations/{conversation_id}", response_model=ConversationDetail)
async def get_conversation(
    conversation_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> ConversationDetail:
    conversation = await _get_conversation(session, conversation_id, user)
    detail = ConversationDetail.model_validate(conversation)
    detail.messages = await _messages_with_meta(session, conversation_id, user.id)
    return detail


@router.patch("/conversations/{conversation_id}", response_model=ConversationOut)
async def update_conversation(
    conversation_id: uuid.UUID,
    payload: ConversationUpdate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> ConversationOut:
    conversation = await _get_conversation(session, conversation_id, user, edit=True)
    if payload.title is not None:
        conversation.title = payload.title.strip()[:200]
    if payload.document_ids is not None:
        conversation.document_ids = [str(doc_id) for doc_id in payload.document_ids]
    if payload.is_archived is not None:
        conversation.is_archived = payload.is_archived
    await session.commit()
    await session.refresh(conversation)
    return ConversationOut.model_validate(conversation)


@router.delete("/conversations/{conversation_id}", response_model=MessageResponse)
async def delete_conversation(
    conversation_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> MessageResponse:
    conversation = await _get_conversation(session, conversation_id, user, edit=True)
    await session.delete(conversation)
    await session.commit()
    await log_audit(
        session,
        action="conversation.delete",
        actor_id=user.id,
        workspace_id=conversation.workspace_id,
        target_type="conversation",
        target_id=str(conversation_id),
    )
    return MessageResponse(message="Conversation deleted.")


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, default=str, ensure_ascii=False)}\n\n"


@router.post("/conversations/{conversation_id}/messages")
async def send_message(
    conversation_id: uuid.UUID,
    payload: ChatRequest,
    request: Request,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):  # type: ignore[no-untyped-def]
    conversation = await _get_conversation(session, conversation_id, user, edit=True)
    await enforce_rate_limit(f"chat:{user.id}", 30)
    # Fail fast with a clear error when the provider is not configured.
    provider = get_provider()

    async def event_stream() -> AsyncIterator[str]:
        try:
            async for event, data in stream_chat(
                conversation_id=conversation_id,
                workspace_id=conversation.workspace_id,
                user_id=user.id,
                content=payload.content,
                document_ids=payload.document_ids,
                regenerate=payload.regenerate,
                provider=provider,
            ):
                yield _sse(event, data)
                if event == "error":
                    break
        except Exception as exc:  # pragma: no cover - catastrophic path
            logger.exception("chat stream crashed")
            yield _sse("error", {"message": str(exc), "code": "stream_crashed"})
        finally:
            yield _sse("close", {})

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/messages/{message_id}/feedback", response_model=MessageResponse)
async def submit_feedback(
    message_id: uuid.UUID,
    payload: FeedbackRequest,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> MessageResponse:
    message = await session.get(Message, message_id)
    if message is None or message.role != MessageRole.ASSISTANT.value:
        raise NotFoundError("Message not found.")
    conversation = await _get_conversation(session, message.conversation_id, user)
    existing = (
        await session.execute(
            select(UserFeedback).where(
                UserFeedback.message_id == message_id, UserFeedback.user_id == user.id
            )
        )
    ).scalar_one_or_none()
    if existing:
        existing.rating = payload.rating
        existing.comment = payload.comment
    else:
        session.add(
            UserFeedback(
                message_id=message_id,
                user_id=user.id,
                rating=payload.rating,
                comment=payload.comment,
            )
        )
    await session.commit()
    await log_audit(
        session,
        action="chat.feedback",
        actor_id=user.id,
        workspace_id=conversation.workspace_id,
        target_type="message",
        target_id=str(message_id),
        detail={"rating": payload.rating},
    )
    return MessageResponse(message="Feedback recorded.")


@router.get("/conversations/{conversation_id}/export", response_class=PlainTextResponse)
async def export_conversation(
    conversation_id: uuid.UUID,
    format: str = Query("markdown", pattern="^(markdown|md)$"),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> PlainTextResponse:
    conversation = await _get_conversation(session, conversation_id, user)
    messages = await _messages_with_meta(session, conversation_id, user.id)
    lines = [f"# {conversation.title}", ""]
    for message in messages:
        author = "You" if message.role == MessageRole.USER.value else "DocMind AI"
        lines.append(f"## {author}")
        lines.append("")
        lines.append(message.content)
        if message.citations:
            lines.append("")
            lines.append("**Sources**")
            for citation in message.citations:
                page = f", page {citation.page_number}" if citation.page_number else ""
                lines.append(f"- {citation.document_name}{page}")
        lines.append("")
        lines.append("---")
        lines.append("")
    body = "\n".join(lines)
    return PlainTextResponse(
        body,
        media_type="text/markdown; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="conversation-{conversation_id}.md"'
        },
    )


@router.get("/chunks/{chunk_id}")
async def get_chunk_context(
    chunk_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> dict:
    chunk = await session.get(DocumentChunk, chunk_id)
    if chunk is None:
        raise NotFoundError("Source passage not found. It may have been deleted with its document.")
    await get_workspace_access(session, user, chunk.workspace_id)
    document = await session.get(Document, chunk.document_id)
    if document is None:
        raise NotFoundError("Source document no longer exists.")
    neighbours = (
        await session.execute(
            select(DocumentChunk)
            .where(
                DocumentChunk.document_id == chunk.document_id,
                DocumentChunk.chunk_index >= max(0, chunk.chunk_index - 1),
                DocumentChunk.chunk_index <= chunk.chunk_index + 1,
            )
            .order_by(DocumentChunk.chunk_index)
        )
    ).scalars().all()
    return {
        "chunk": {
            "id": str(chunk.id),
            "document_id": str(chunk.document_id),
            "document_name": chunk.document_name,
            "page_number": chunk.page_number,
            "section": chunk.section,
            "content": chunk.content,
            "chunk_index": chunk.chunk_index,
        },
        "document": {
            "id": str(document.id),
            "name": document.name,
            "extension": document.extension,
            "mime_type": document.mime_type,
            "page_count": document.page_count,
            "file_url": f"/api/v1/documents/{document.id}/file",
        },
        "neighbours": [
            {
                "id": str(item.id),
                "content": item.content,
                "page_number": item.page_number,
                "chunk_index": item.chunk_index,
            }
            for item in neighbours
        ],
    }


@router.get("/providers/status")
async def providers_status(user: User = Depends(get_current_user)) -> dict:
    return provider_status()
