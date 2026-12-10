"""Chunking, fusion, citation and hybrid-retrieval tests."""

from __future__ import annotations

import uuid

from app.core.database import SessionLocal
from app.rag.citations import render_citation_links
from app.rag.chunker import chunk_document
from app.rag.parser import ParsedDocument, ParsedPage
from app.rag.reranker import LexicalReranker
from app.rag.retriever import RetrievedChunk, reciprocal_rank_fusion, retrieve
from app.rag.vector_store import SearchHit
from tests.helpers import personal_workspace, register, upload_text, wait_until_indexed


def test_chunker_preserves_pages_and_sections():
    text = (
        "# Overview\n\n"
        "DocMind indexes documents and answers questions with citations. "
        "It supports hybrid retrieval over dense and sparse representations.\n\n"
        "## Security\n\n"
        "Every query is scoped to a workspace so tenants cannot read each other's data. "
        "Access tokens are short lived and refresh tokens rotate on every use."
    )
    parsed = ParsedDocument(pages=[ParsedPage(page_number=2, text=text)])
    chunks = chunk_document(parsed, chunk_size=120, overlap=20)
    assert chunks
    assert all(chunk.page_number == 2 for chunk in chunks)
    assert chunks[0].section == "Overview"
    assert any(chunk.section == "Security" for chunk in chunks)
    assert [chunk.index for chunk in chunks] == list(range(len(chunks)))


def test_reciprocal_rank_fusion_promotes_agreement():
    a, b, c = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    dense = [SearchHit(a, 0.9, 0), SearchHit(b, 0.8, 1)]
    sparse = [SearchHit(b, 7.1, 0), SearchHit(c, 6.2, 1)]
    fused = reciprocal_rank_fusion(dense, sparse)
    assert fused[b]["fused"] > fused[a]["fused"]
    assert fused[b]["fused"] > fused[c]["fused"]
    assert fused[b]["dense"] == 0.8
    assert fused[b]["sparse"] == 7.1


def test_lexical_reranker_is_bounded_and_orders_relevance():
    reranker = LexicalReranker()
    scores = reranker.score(
        "What is the refund window?",
        [
            "Customers may request a refund within 30 days of purchase.",
            "The annual plan renews automatically every January.",
        ],
    )
    assert all(0.0 <= score <= 1.0 for score in scores)
    assert scores[0] > scores[1]
    assert reranker.calibrated is True


def test_citation_markers_are_validated_and_rewritten():
    chunk = RetrievedChunk(
        chunk_id=uuid.uuid4(),
        document_id=uuid.uuid4(),
        document_name="Q3 Report.pdf",
        page_number=4,
        section=None,
        content="Revenue increased by 12 percent.",
        chunk_index=0,
        rerank_score=0.97,
        rank=1,
    )
    rendered, used, invalid = render_citation_links(
        "Revenue increased by 12 percent [1]. An invented claim [9].", [chunk]
    )
    assert used == [1]
    assert invalid == [9]
    assert f"(cite:{chunk.chunk_id})" in rendered
    assert "[9]" not in rendered
    assert "Q3 Report.pdf" in rendered


async def test_hybrid_retrieval_and_workspace_isolation(client, second_client):
    await register(client)
    workspace = await personal_workspace(client)
    refund = await upload_text(
        client,
        workspace["id"],
        name="refund.txt",
        text=(
            "Refund Policy. Customers may request a refund within 30 days of purchase. "
            "Refunds are processed within five business days to the original payment method."
        ),
    )
    await wait_until_indexed(client, refund["document"]["id"])
    pricing = await upload_text(
        client,
        workspace["id"],
        name="pricing.txt",
        text=(
            "Pricing. The annual plan costs $1,250.00 and renews on 2026-01-15. "
            "Late payments incur a two percent monthly fee."
        ),
    )
    await wait_until_indexed(client, pricing["document"]["id"])

    async with SessionLocal() as session:
        result = await retrieve(
            session,
            workspace_id=uuid.UUID(workspace["id"]),
            query="How many days does a customer have to request a refund?",
            top_k=10,
            rerank_top_k=5,
        )
    assert result.chunks, "retrieval should return at least one chunk"
    assert result.chunks[0].document_name == "refund.txt"
    assert result.candidate_counts["dense"] >= 1
    assert result.candidate_counts["sparse"] >= 1
    assert result.embedding_backend == "hash-lexical"

    # A second tenant with different content must never see the first tenant's data.
    await register(second_client, full_name="Other Tenant")
    other_workspace = await personal_workspace(second_client)
    beta = await upload_text(
        second_client,
        other_workspace["id"],
        name="beta.txt",
        text="Project Beta is a secret internal roadmap about quantum zebras.",
    )
    await wait_until_indexed(second_client, beta["document"]["id"])

    async with SessionLocal() as session:
        cross = await retrieve(
            session,
            workspace_id=uuid.UUID(workspace["id"]),
            query="Project Beta quantum zebras roadmap",
            top_k=10,
            rerank_top_k=5,
        )
    assert all(chunk.document_name != "beta.txt" for chunk in cross.chunks)

    async with SessionLocal() as session:
        own = await retrieve(
            session,
            workspace_id=uuid.UUID(other_workspace["id"]),
            query="Project Beta quantum zebras",
            top_k=10,
            rerank_top_k=5,
        )
    assert own.chunks
    assert own.chunks[0].document_name == "beta.txt"
