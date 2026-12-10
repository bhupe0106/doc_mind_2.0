"""Hybrid retrieval: dense + sparse, Reciprocal Rank Fusion, dedupe, rerank."""

from __future__ import annotations

import logging
import time
import uuid
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.document import Document, DocumentChunk
from app.rag.embeddings import embed_query, tokenize
from app.rag.reranker import get_reranker
from app.rag.vector_store import SearchHit, get_vector_store

logger = logging.getLogger("docmind.retriever")

RRF_K = 60
NEAR_DUPLICATE_JACCARD = 0.85


@dataclass
class RetrievedChunk:
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_name: str
    page_number: int | None
    section: str | None
    content: str
    chunk_index: int
    dense_score: float = 0.0
    sparse_score: float = 0.0
    fused_score: float = 0.0
    rerank_score: float = 0.0
    rank: int = 0
    metrics: dict = field(default_factory=dict)


@dataclass
class RetrievalResult:
    chunks: list[RetrievedChunk]
    query: str
    retrieval_latency_ms: float
    reranker: str
    candidate_counts: dict
    embedding_backend: str
    vector_backend: str
    filtered_low_relevance: int = 0


def _jaccard(a: str, b: str) -> float:
    left = set(tokenize(a))
    right = set(tokenize(b))
    if not left or not right:
        return 0.0
    return len(left & right) / len(left | right)


def reciprocal_rank_fusion(
    dense_hits: list[SearchHit],
    sparse_hits: list[SearchHit],
    *,
    k: int = RRF_K,
) -> dict[uuid.UUID, dict[str, float]]:
    scores: dict[uuid.UUID, dict[str, float]] = {}
    for rank, hit in enumerate(dense_hits, start=1):
        entry = scores.setdefault(hit.chunk_id, {"fused": 0.0, "dense": hit.score, "sparse": 0.0})
        entry["fused"] += 1.0 / (k + rank)
        entry["dense"] = max(entry["dense"], hit.score)
    for rank, hit in enumerate(sparse_hits, start=1):
        entry = scores.setdefault(hit.chunk_id, {"fused": 0.0, "dense": 0.0, "sparse": hit.score})
        entry["fused"] += 1.0 / (k + rank)
        entry["sparse"] = max(entry["sparse"], hit.score)
    return scores


async def retrieve(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    query: str,
    document_ids: list[uuid.UUID] | None = None,
    top_k: int | None = None,
    rerank_top_k: int | None = None,
    min_score: float | None = None,
) -> RetrievalResult:
    started = time.perf_counter()
    from app.rag.embeddings import get_embedder

    embedder = get_embedder()
    store = get_vector_store()
    top_k = top_k or settings.retrieval_top_k
    rerank_top_k = rerank_top_k or settings.rerank_top_k
    min_score = settings.min_relevance_score if min_score is None else min_score

    # Guard against fetching documents outside the workspace: validate explicitly.
    if document_ids:
        allowed = set(
            (
                await session.execute(
                    select(Document.id).where(
                        Document.workspace_id == workspace_id,
                        Document.id.in_(document_ids),
                    )
                )
            )
            .scalars()
            .all()
        )
        document_ids = [doc_id for doc_id in document_ids if doc_id in allowed]
        if not document_ids:
            return RetrievalResult(
                chunks=[],
                query=query,
                retrieval_latency_ms=(time.perf_counter() - started) * 1000,
                reranker="none",
                candidate_counts={"dense": 0, "sparse": 0, "fused": 0},
                embedding_backend=embedder.name,
                vector_backend=store.name,
            )

    query_vector = embed_query(query)
    dense_hits, sparse_hits = await _run_searches(
        store, workspace_id, query, query_vector, top_k, document_ids
    )
    fused = reciprocal_rank_fusion(dense_hits, sparse_hits)
    if not fused:
        return RetrievalResult(
            chunks=[],
            query=query,
            retrieval_latency_ms=(time.perf_counter() - started) * 1000,
            reranker="none",
            candidate_counts={"dense": len(dense_hits), "sparse": len(sparse_hits), "fused": 0},
            embedding_backend=embedder.name,
            vector_backend=store.name,
        )

    candidate_ids = list(fused.keys())
    rows = (
        await session.execute(
            select(DocumentChunk, Document.name)
            .join(Document, Document.id == DocumentChunk.document_id)
            .where(
                DocumentChunk.id.in_(candidate_ids),
                DocumentChunk.workspace_id == workspace_id,
            )
        )
    ).all()

    candidates: list[RetrievedChunk] = []
    seen_contents: list[str] = []
    for chunk, document_name in rows:
        scores = fused.get(chunk.id)
        if not scores:
            continue
        if any(_jaccard(chunk.content, existing) >= NEAR_DUPLICATE_JACCARD for existing in seen_contents):
            continue
        seen_contents.append(chunk.content)
        candidates.append(
            RetrievedChunk(
                chunk_id=chunk.id,
                document_id=chunk.document_id,
                document_name=document_name,
                page_number=chunk.page_number,
                section=chunk.section,
                content=chunk.content,
                chunk_index=chunk.chunk_index,
                dense_score=scores["dense"],
                sparse_score=scores["sparse"],
                fused_score=scores["fused"],
            )
        )
    candidates.sort(key=lambda item: item.fused_score, reverse=True)
    candidates = candidates[: max(top_k, rerank_top_k)]

    reranker = get_reranker()
    passages = [candidate.content for candidate in candidates]
    scores = reranker.score(query, passages) if passages else []
    scored = [
        (candidate, score) for candidate, score in zip(candidates, scores)
    ]
    scored.sort(key=lambda item: item[1], reverse=True)

    if reranker.calibrated:
        relevant = [(candidate, score) for candidate, score in scored if score >= min_score]
        filtered = len(scored) - len(relevant)
    else:
        # Cross-encoder logits are not calibrated probabilities; keep the ranked
        # candidates rather than discarding relevant passages with low sigmoid.
        relevant = scored
        filtered = 0
    selected = relevant[:rerank_top_k]
    final: list[RetrievedChunk] = []
    for rank, (candidate, score) in enumerate(selected, start=1):
        candidate.rerank_score = round(float(score), 4)
        candidate.rank = rank
        final.append(candidate)

    latency = (time.perf_counter() - started) * 1000
    logger.info(
        "retrieval workspace=%s dense=%s sparse=%s fused=%s selected=%s latency=%.1fms",
        workspace_id,
        len(dense_hits),
        len(sparse_hits),
        len(fused),
        len(final),
        latency,
    )
    return RetrievalResult(
        chunks=final,
        query=query,
        retrieval_latency_ms=latency,
        reranker=reranker.name,
        candidate_counts={
            "dense": len(dense_hits),
            "sparse": len(sparse_hits),
            "fused": len(fused),
            "after_dedupe": len(candidates),
            "passed_threshold": len(relevant),
        },
        embedding_backend=embedder.name,
        vector_backend=store.name,
        filtered_low_relevance=filtered,
    )


async def _run_searches(
    store,  # type: ignore[no-untyped-def]
    workspace_id: uuid.UUID,
    query: str,
    query_vector: list[float],
    top_k: int,
    document_ids: list[uuid.UUID] | None,
) -> tuple[list[SearchHit], list[SearchHit]]:
    dense_hits = await store.search_dense(workspace_id, query_vector, top_k, document_ids)
    sparse_hits = await store.search_sparse(workspace_id, query, top_k, document_ids)
    return dense_hits, sparse_hits
