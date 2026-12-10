"""Offline retrieval benchmark for DocMind AI 2.0.

Indexes the sample PDFs with the real parser, chunker, embedder and vector store,
then measures retrieval quality for three strategies:

    dense          cosine similarity over dense vectors only
    hybrid         dense + BM25 sparse fused with Reciprocal Rank Fusion (no rerank)
    hybrid_rerank  hybrid candidates re-scored by the configured reranker

Ground truth lives in ``evaluation/questions.jsonl`` (document + page + evidence
span). A chunk is relevant when it contains the evidence span, falling back to a
document + page match. Reported numbers come from this run only; nothing is
fabricated.

Usage (from the repository root)::

    .venv/Scripts/python.exe evaluation/benchmark.py
    .venv/Scripts/python.exe evaluation/benchmark.py --embedding hash --reranker lexical
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
API_ROOT = ROOT / "apps" / "api"
sys.path.insert(0, str(API_ROOT))

SAMPLES = ROOT / "docs" / "sample_documents"
QUESTIONS = ROOT / "evaluation" / "questions.jsonl"
REPORTS = ROOT / "evaluation" / "reports"
DB_PATH = ROOT / "data" / "eval" / "benchmark.db"
TOP_K = 20
EVAL_K = 5


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="DocMind retrieval benchmark")
    parser.add_argument("--embedding", choices=["auto", "hash", "sentence-transformers"], default="auto")
    parser.add_argument("--reranker", choices=["auto", "lexical", "cross-encoder"], default="lexical")
    parser.add_argument("--top-k", type=int, default=TOP_K)
    parser.add_argument("--eval-k", type=int, default=EVAL_K)
    return parser.parse_args()


def configure_environment(args: argparse.Namespace) -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    DB_PATH.unlink(missing_ok=True)
    os.environ.update(
        {
            "APP_ENV": "development",
            "DEBUG": "false",
            "SECRET_KEY": "evaluation-secret-key-0123456789abcdef0123456789abcdef",
            "DATABASE_URL": f"sqlite+aiosqlite:///{DB_PATH.as_posix()}",
            "VECTOR_STORE": "local",
            "EMBEDDING_BACKEND": args.embedding,
            "RERANKER_BACKEND": args.reranker,
            "ENABLE_RERANKER": "true",
            "LLM_PROVIDER": "extractive",
            "CACHE_ENABLED": "false",
            "RATE_LIMIT_PER_MINUTE": "100000",
        }
    )


def normalise(text: str) -> str:
    return re.sub(r"\s+", "", text).lower()


@dataclass
class ChunkMeta:
    chunk_id: uuid.UUID
    document: str
    page: int | None
    content: str


@dataclass
class MethodScore:
    name: str
    recall: float = 0.0
    mrr: float = 0.0
    page_top1: float = 0.0
    latency_ms: float = 0.0
    evaluated: int = 0


async def build_index() -> tuple[uuid.UUID, list[ChunkMeta], dict]:
    from app.core.database import Base, SessionLocal, engine
    from app.models.document import Document, DocumentChunk, EmbeddingPoint
    from app.models.user import User
    from app.models.workspace import Workspace
    from app.rag.chunker import chunk_document
    from app.rag.embeddings import embed_documents, sparse_encode
    from app.rag.parser import parse_document
    from app.core.config import settings

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    user_id = uuid.uuid4()
    workspace_id = uuid.uuid4()
    metas: list[ChunkMeta] = []

    async with SessionLocal() as session:
        session.add(
            User(
                id=user_id,
                email="evaluation@docmind.dev",
                full_name="Evaluation Harness",
                hashed_password=None,
            )
        )
        session.add(
            Workspace(
                id=workspace_id,
                name="Evaluation Workspace",
                description="Offline retrieval benchmark",
                owner_id=user_id,
                is_personal=True,
            )
        )
        await session.flush()

        for pdf in sorted(SAMPLES.glob("*.pdf")):
            parsed = parse_document(pdf, "pdf")
            chunks = chunk_document(
                parsed,
                chunk_size=settings.chunk_size,
                overlap=settings.chunk_overlap,
                max_chunks=settings.max_chunks_per_document,
            )
            if not chunks:
                continue
            vectors = embed_documents([chunk.content for chunk in chunks])

            document_id = uuid.uuid4()
            document = Document(
                id=document_id,
                workspace_id=workspace_id,
                uploaded_by=user_id,
                name=pdf.name,
                original_filename=pdf.name,
                storage_key=f"evaluation/{pdf.name}",
                mime_type="application/pdf",
                extension="pdf",
                size_bytes=pdf.stat().st_size,
                checksum_sha256=uuid.uuid4().hex + uuid.uuid4().hex[:32],
                status="indexed",
                page_count=len(parsed.pages),
                chunk_count=len(chunks),
                tags=["evaluation"],
                doc_metadata={"source": "benchmark"},
            )
            session.add(document)
            await session.flush()

            for chunk, vector in zip(chunks, vectors, strict=True):
                chunk_id = uuid.uuid4()
                session.add(
                    DocumentChunk(
                        id=chunk_id,
                        document_id=document_id,
                        workspace_id=workspace_id,
                        user_id=user_id,
                        document_name=pdf.name,
                        chunk_index=chunk.index,
                        page_number=chunk.page_number,
                        section=chunk.section,
                        content=chunk.content,
                        token_count=chunk.token_count,
                        char_start=chunk.char_start,
                        char_end=chunk.char_end,
                    )
                )
                session.add(
                    EmbeddingPoint(
                        id=uuid.uuid4(),
                        collection=settings.qdrant_collection,
                        chunk_id=chunk_id,
                        document_id=document_id,
                        workspace_id=workspace_id,
                        dense=vector,
                        sparse_terms=list(sparse_encode(chunk.content).keys()),
                    )
                )
                metas.append(
                    ChunkMeta(
                        chunk_id=chunk_id,
                        document=pdf.name,
                        page=chunk.page_number,
                        content=chunk.content,
                    )
                )
        await session.commit()

    from app.rag.embeddings import get_embedder
    from app.rag.reranker import get_reranker

    info = {
        "embedding_backend": get_embedder().name,
        "embedding_dim": getattr(get_embedder(), "dim", None),
        "reranker": get_reranker().name,
        "documents": len(list(SAMPLES.glob("*.pdf"))),
        "chunks": len(metas),
    }
    return workspace_id, metas, info


def resolve_gold(question: dict, metas: list[ChunkMeta]) -> set[uuid.UUID]:
    evidence = normalise(question["evidence"])
    matches = {meta.chunk_id for meta in metas if evidence in normalise(meta.content)}
    if matches:
        return matches
    doc = question["document"]
    page = question.get("page")
    return {
        meta.chunk_id
        for meta in metas
        if meta.document == doc and (page is None or meta.page == page)
    }


async def run(args: argparse.Namespace) -> int:
    configure_environment(args)

    from app.core.database import SessionLocal
    from app.rag.embeddings import embed_query
    from app.rag.retriever import reciprocal_rank_fusion, retrieve
    from app.rag.vector_store import get_vector_store

    workspace_id, metas, info = await build_index()
    meta_by_id = {meta.chunk_id: meta for meta in metas}
    store = get_vector_store()

    questions = [json.loads(line) for line in QUESTIONS.read_text(encoding="utf-8").splitlines() if line.strip()]
    if len(questions) < 50:
        raise SystemExit(f"Expected at least 50 labelled questions, found {len(questions)}")

    methods: dict[str, MethodScore] = {
        "dense": MethodScore("dense"),
        "hybrid": MethodScore("hybrid"),
        "hybrid_rerank": MethodScore("hybrid_rerank"),
    }
    per_question: list[dict] = []

    async with SessionLocal() as session:
        for question in questions:
            gold = resolve_gold(question, metas)
            query = question["question"]

            started = time.perf_counter()
            dense_hits = await store.search_dense(workspace_id, embed_query(query), args.top_k)
            dense_ms = (time.perf_counter() - started) * 1000

            started = time.perf_counter()
            dense_all, sparse_all = await _search_both(store, workspace_id, query, args.top_k)
            fused = reciprocal_rank_fusion(dense_all, sparse_all)
            hybrid_ids = [chunk_id for chunk_id, _ in sorted(fused.items(), key=lambda item: item[1]["fused"], reverse=True)]
            hybrid_ms = (time.perf_counter() - started) * 1000

            result = await retrieve(
                session,
                workspace_id=workspace_id,
                query=query,
                top_k=args.top_k,
                rerank_top_k=args.eval_k,
            )
            rerank_ids = [chunk.chunk_id for chunk in result.chunks]

            ranked = {
                "dense": ([hit.chunk_id for hit in dense_hits], dense_ms),
                "hybrid": (hybrid_ids, hybrid_ms),
                "hybrid_rerank": (rerank_ids, result.retrieval_latency_ms),
            }

            row = {
                "id": question["id"],
                "question": query,
                "document": question["document"],
                "page": question.get("page"),
                "gold_chunks": len(gold),
                "results": {},
            }
            for name, (ids, latency) in ranked.items():
                top = ids[: args.eval_k]
                hit_rank = next((r for r, chunk_id in enumerate(top, start=1) if chunk_id in gold), None)
                recall = 1.0 if hit_rank else 0.0
                mrr = 1.0 / hit_rank if hit_rank else 0.0
                top_page = meta_by_id.get(ids[0]) if ids else None
                page_hit = (
                    1.0
                    if top_page
                    and top_page.document == question["document"]
                    and top_page.page == question.get("page")
                    else 0.0
                )
                score = methods[name]
                score.recall += recall
                score.mrr += mrr
                score.page_top1 += page_hit
                score.latency_ms += latency
                score.evaluated += 1
                row["results"][name] = {
                    "recall": recall,
                    "mrr": round(mrr, 4),
                    "page_top1": page_hit,
                    "latency_ms": round(latency, 2),
                    "top_document": top_page.document if top_page else None,
                    "top_page": top_page.page if top_page else None,
                }
            per_question.append(row)

    for score in methods.values():
        if score.evaluated:
            score.recall /= score.evaluated
            score.mrr /= score.evaluated
            score.page_top1 /= score.evaluated
            score.latency_ms /= score.evaluated

    REPORTS.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    payload = {
        "generated_at": stamp,
        "dataset": {"questions": len(questions), "path": str(QUESTIONS.relative_to(ROOT))},
        "config": {"top_k": args.top_k, "eval_k": args.eval_k, **info},
        "metrics": {
            name: {
                "recall_at_k": round(score.recall, 4),
                "mrr_at_k": round(score.mrr, 4),
                "page_top1_accuracy": round(score.page_top1, 4),
                "avg_latency_ms": round(score.latency_ms, 2),
                "questions": score.evaluated,
            }
            for name, score in methods.items()
        },
        "per_question": per_question,
    }
    json_path = REPORTS / f"benchmark_{stamp}.json"
    json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    lines = [
        "# DocMind Retrieval Benchmark",
        "",
        f"Generated: {stamp} (UTC)",
        "",
        f"- Questions: {len(questions)}",
        f"- Documents: {info['documents']} · Chunks: {info['chunks']}",
        f"- Embedding: {info['embedding_backend']} (dim {info['embedding_dim']})",
        f"- Reranker: {info['reranker']}",
        f"- top_k={args.top_k}, eval_k={args.eval_k}",
        "",
        "| Strategy | Recall@k | MRR@k | Top-1 page accuracy | Avg latency (ms) |",
        "| --- | --- | --- | --- | --- |",
    ]
    for name, score in methods.items():
        lines.append(
            f"| {name} | {score.recall:.3f} | {score.mrr:.3f} | {score.page_top1:.3f} | {score.latency_ms:.1f} |"
        )
    lines += [
        "",
        "Recall@k = share of questions whose gold chunk appears in the top-k results. "
        "MRR@k = mean reciprocal rank of the first gold chunk. "
        "Top-1 page accuracy = share of questions whose first result matches the labelled document and page.",
        "",
        "Relevance is defined by the evidence span in `evaluation/questions.jsonl`; "
        "these numbers are produced by this run and are not estimates.",
    ]
    md_path = REPORTS / f"benchmark_{stamp}.md"
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print("\n".join(lines))
    print(f"\nJSON: {json_path.relative_to(ROOT)}")
    print(f"Markdown: {md_path.relative_to(ROOT)}")
    return 0


async def _search_both(store, workspace_id, query, top_k):  # type: ignore[no-untyped-def]
    from app.rag.embeddings import embed_query

    dense = await store.search_dense(workspace_id, embed_query(query), top_k)
    sparse = await store.search_sparse(workspace_id, query, top_k)
    return dense, sparse


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run(parse_args())))
