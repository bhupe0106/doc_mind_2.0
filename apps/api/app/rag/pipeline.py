"""End-to-end RAG chat pipeline with persistence and SSE-friendly events."""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import AsyncIterator
from datetime import datetime, timezone

from sqlalchemy import delete, func, select

from app.core.config import settings
from app.core.database import SessionLocal
from app.models.chat import Citation, Conversation, Message
from app.models.document import Document
from app.models.enums import MessageRole
from app.providers.base import LLMProvider
from app.rag.citations import (
    build_citation_payloads,
    render_citation_links,
    source_previews,
)
from app.rag.embeddings import get_embedder, tokenize
from app.rag.generator import build_generation_context
from app.rag.guardrails import (
    REFUSAL,
    clean_answer,
    detect_injection,
    is_refusal,
    sanitize_input,
)
from app.rag.query_rewriter import rewrite_query
from app.rag.retriever import RetrievalResult, retrieve
from app.services.usage import log_usage

logger = logging.getLogger("docmind.pipeline")

Event = tuple[str, dict]


async def _history(conversation_id: uuid.UUID, limit: int = 20) -> list[Message]:
    async with SessionLocal() as session:
        rows = (
            await session.execute(
                select(Message)
                .where(Message.conversation_id == conversation_id, Message.role != MessageRole.SYSTEM.value)
                .order_by(Message.created_at)
            )
        ).scalars().all()
    return list(rows)[-limit:]


def _estimate_tokens(text: str) -> int:
    return max(0, len(tokenize(text)))


async def stream_chat(
    *,
    conversation_id: uuid.UUID,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    content: str,
    document_ids: list[uuid.UUID] | None,
    regenerate: bool,
    provider: LLMProvider,
) -> AsyncIterator[Event]:
    started = time.perf_counter()
    question = sanitize_input(content)
    history = await _history(conversation_id)
    stored_document_ids: list[uuid.UUID] = []
    conversation_title = ""

    async with SessionLocal() as session:
        conversation = await session.get(Conversation, conversation_id)
        if conversation is None:
            yield "error", {"message": "Conversation not found.", "code": "not_found"}
            return
        conversation_title = conversation.title
        stored_document_ids = [uuid.UUID(str(item)) for item in (conversation.document_ids or [])]

    if regenerate:
        # Reuse the last user message and drop assistant replies after it.
        last_user = next((m for m in reversed(history) if m.role == MessageRole.USER.value), None)
        if last_user is None:
            yield "error", {"message": "Nothing to regenerate: no previous user message.", "code": "nothing_to_regenerate"}
            return
        question = last_user.content
        async with SessionLocal() as session:
            last_user_id = last_user.id
            await session.execute(
                delete(Message).where(
                    Message.conversation_id == conversation_id,
                    Message.role == MessageRole.ASSISTANT.value,
                    Message.created_at >= last_user.created_at,
                )
            )
            await session.commit()
        history = [m for m in history if m.created_at < last_user.created_at]
        if document_ids is not None:
            stored_document_ids = document_ids
        logger.info("regenerating answer for conversation=%s after message=%s", conversation_id, last_user_id)
    else:
        async with SessionLocal() as session:
            conversation = await session.get(Conversation, conversation_id)
            if conversation is None:
                yield "error", {"message": "Conversation not found.", "code": "not_found"}
                return
            stored_document_ids = [uuid.UUID(str(item)) for item in (conversation.document_ids or [])]
            if document_ids is not None:
                stored_document_ids = document_ids
                conversation.document_ids = [str(item) for item in document_ids]
            user_message = Message(
                conversation_id=conversation_id,
                role=MessageRole.USER.value,
                content=question,
            )
            session.add(user_message)
            if conversation.title in ("", "New conversation"):
                conversation.title = question[:80]
                conversation_title = conversation.title
            conversation.updated_at = datetime.now(timezone.utc)
            conversation.provider = provider.name
            conversation.model = provider.model
            await session.commit()
            await session.refresh(user_message)

    effective_docs: list[uuid.UUID] | None = stored_document_ids or None
    if effective_docs:
        async with SessionLocal() as session:
            allowed = set(
                (
                    await session.execute(
                        select(Document.id).where(
                            Document.workspace_id == workspace_id,
                            Document.id.in_(effective_docs),
                        )
                    )
                ).scalars().all()
            )
            effective_docs = [doc_id for doc_id in effective_docs if doc_id in allowed]
            if not effective_docs:
                yield "error", {
                    "message": "None of the selected documents belong to this workspace.",
                    "code": "invalid_document_scope",
                }
                return

    history_pairs = [(m.role, m.content) for m in history]
    rewritten = rewrite_query(question, history_pairs)
    flagged: dict[int, list[str]] = {}

    yield "meta", {
        "conversation_id": str(conversation_id),
        "provider": provider.name,
        "model": provider.model,
        "generative": provider.is_generative,
        "rewritten_query": rewritten,
        "title": conversation_title,
        "document_ids": [str(d) for d in effective_docs] if effective_docs else [],
    }

    retrieval_started = time.perf_counter()
    try:
        async with SessionLocal() as retrieval_session:
            result = await retrieve(
                retrieval_session,
                workspace_id=workspace_id,
                query=rewritten,
                document_ids=effective_docs,
            )
    except Exception as exc:
        logger.exception("retrieval failed")
        yield "error", {"message": f"Retrieval failed: {exc}", "code": "retrieval_failed"}
        return
    retrieval_latency = result.retrieval_latency_ms

    yield "retrieval", {
        "latency_ms": round(retrieval_latency, 1),
        "reranker": result.reranker,
        "embedding_backend": result.embedding_backend,
        "vector_backend": result.vector_backend,
        "candidates": result.candidate_counts,
        "filtered_low_relevance": result.filtered_low_relevance,
    }

    chunks = result.chunks
    injection_flags: dict[int, list[str]] = {}
    for index, chunk in enumerate(chunks, start=1):
        labels = detect_injection(chunk.content)
        if labels:
            injection_flags[index] = labels
    yield "sources", {"sources": source_previews(chunks), "flagged": injection_flags}

    usage_prompt_tokens = 0
    usage_completion_tokens = 0
    raw_answer = ""
    assistant_message_id = uuid.uuid4()
    generation_started: float | None = None

    if not chunks:
        generation_started = time.perf_counter()
        final_text = REFUSAL
        for word in REFUSAL.split(" "):
            yield "token", {"text": word + " "}
        raw_answer = REFUSAL
        used_indices: list[int] = []
        invalid_indices: list[int] = []
    else:
        provider.last_usage = None
        context = build_generation_context(
            question=question,
            history=[{"role": m.role, "content": m.content} for m in history],
            chunks=chunks,
            injection_flags=injection_flags,
        )
        generation_started = time.perf_counter()
        try:
            async for token in provider.stream(
                context.messages,
                context=context.context_texts,
                question=question,
            ):
                raw_answer += token
                yield "token", {"text": token}
        except Exception as exc:
            logger.warning("generation failed: %s", exc)
            partial = clean_answer(raw_answer)
            elapsed = (time.perf_counter() - started) * 1000
            if partial:
                async with SessionLocal() as session:
                    session.add(
                        Message(
                            id=assistant_message_id,
                            conversation_id=conversation_id,
                            role=MessageRole.ASSISTANT.value,
                            content=partial,
                            provider=provider.name,
                            model=provider.model,
                            rewritten_query=rewritten,
                            is_error=True,
                            retrieval_meta=result.candidate_counts,
                        )
                    )
                    await session.commit()
                    await log_usage(
                        session,
                        kind="chat",
                        user_id=user_id,
                        workspace_id=workspace_id,
                        provider=provider.name,
                        model=provider.model,
                        latency_ms=elapsed,
                        retrieval_latency_ms=retrieval_latency,
                        success=False,
                        error_code="generation_failed",
                        detail={"error": str(exc)[:300]},
                    )
            yield "error", {
                "message": f"The AI provider failed: {exc}",
                "code": "generation_failed",
                "partial": partial,
            }
            return

        generation_latency = (time.perf_counter() - generation_started) * 1000
        usage = provider.last_usage
        if usage and (usage.prompt_tokens or usage.completion_tokens):
            usage_prompt_tokens = usage.prompt_tokens
            usage_completion_tokens = usage.completion_tokens
        else:
            usage_prompt_tokens = sum(_estimate_tokens(m["content"]) for m in context.messages)
            usage_completion_tokens = _estimate_tokens(raw_answer)

        cleaned = clean_answer(raw_answer)
        if is_refusal(cleaned):
            final_text = REFUSAL
            used_indices, invalid_indices = [], []
        else:
            final_text, used_indices, invalid_indices = render_citation_links(cleaned, chunks)

    generation_latency = (
        (time.perf_counter() - generation_started) * 1000 if generation_started else 0.0
    )
    total_latency = (time.perf_counter() - started) * 1000
    grounded = bool(used_indices)
    citation_payloads = build_citation_payloads(chunks, used_indices)

    # Persist assistant message + citations in one transaction.
    async with SessionLocal() as session:
        message = Message(
            id=assistant_message_id,
            conversation_id=conversation_id,
            role=MessageRole.ASSISTANT.value,
            content=final_text,
            provider=provider.name,
            model=provider.model,
            prompt_tokens=usage_prompt_tokens,
            completion_tokens=usage_completion_tokens,
            latency_ms=round(total_latency, 1),
            retrieval_latency_ms=round(retrieval_latency, 1),
            generation_latency_ms=round(generation_latency, 1),
            rewritten_query=rewritten,
            retrieval_meta={
                **result.candidate_counts,
                "reranker": result.reranker,
                "embedding_backend": result.embedding_backend,
                "vector_backend": result.vector_backend,
                "flagged_excerpts": list(injection_flags.keys()),
                "invalid_citation_markers": invalid_indices,
            },
            grounded=grounded,
        )
        session.add(message)
        # Flush the message first so citation rows can satisfy their foreign key
        # even if SQLAlchemy's unit of work orders same-flush inserts oddly.
        await session.flush()
        for payload in citation_payloads:
            session.add(
                Citation(
                    message_id=message.id,
                    chunk_id=payload.chunk_id,
                    document_id=payload.document_id,
                    document_name=payload.document_name,
                    page_number=payload.page_number,
                    section=payload.section,
                    quote=payload.quote,
                    score=payload.score,
                    rank=payload.rank,
                )
            )
        conversation = await session.get(Conversation, conversation_id)
        if conversation:
            count = (
                await session.execute(
                    select(func.count(Message.id)).where(Message.conversation_id == conversation_id)
                )
            ).scalar_one()
            conversation.message_count = int(count) + 1
            conversation.updated_at = datetime.now(timezone.utc)
            if conversation.title in ("", "New conversation"):
                conversation.title = question[:80]
                conversation_title = conversation.title
        await session.commit()
        await log_usage(
            session,
            kind="chat",
            user_id=user_id,
            workspace_id=workspace_id,
            provider=provider.name,
            model=provider.model,
            prompt_tokens=usage_prompt_tokens,
            completion_tokens=usage_completion_tokens,
            latency_ms=round(total_latency, 1),
            retrieval_latency_ms=round(retrieval_latency, 1),
            generation_latency_ms=round(generation_latency, 1),
            success=True,
            detail={
                "grounded": grounded,
                "citations": len(citation_payloads),
                "usage_estimated": provider.last_usage is None,
                "refusal": final_text == REFUSAL,
            },
        )

    yield "final", {
        "content": final_text,
        "grounded": grounded,
        "refusal": final_text == REFUSAL,
        "citations": [
            {
                "chunk_id": str(payload.chunk_id),
                "document_id": str(payload.document_id),
                "document_name": payload.document_name,
                "page_number": payload.page_number,
                "section": payload.section,
                "quote": payload.quote,
                "score": payload.score,
                "rank": payload.rank,
            }
            for payload in citation_payloads
        ],
        "invalid_citation_count": len(invalid_indices),
    }
    yield "done", {
        "message_id": str(assistant_message_id),
        "title": conversation_title,
        "latency_ms": round(total_latency, 1),
        "retrieval_latency_ms": round(retrieval_latency, 1),
        "generation_latency_ms": round(generation_latency, 1),
        "prompt_tokens": usage_prompt_tokens,
        "completion_tokens": usage_completion_tokens,
        "provider": provider.name,
        "model": provider.model,
        "grounded": grounded,
    }
