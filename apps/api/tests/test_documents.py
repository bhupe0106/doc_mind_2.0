"""Document upload, ingestion, listing and deletion tests."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select

from app.models.document import DocumentChunk, EmbeddingPoint
from tests.helpers import (
    personal_workspace,
    register,
    upload_file,
    upload_text,
    wait_until_indexed,
)

REFUND_TEXT = (
    "# Refund Policy\n\n"
    "Customers may request a refund within 30 days of purchase. Refunds are returned "
    "to the original payment method within five business days. Digital subscriptions "
    "are non-refundable after the first 14 days. Contact support@docmind.dev with the "
    "invoice number for assistance.\n\n"
    "## Fees\n\n"
    "The annual plan costs $1,250.00 and renews on 2026-01-15. Late payments incur a "
    "2 percent monthly fee."
)


async def test_text_upload_is_ingested_and_retrievable(client):
    await register(client)
    workspace = await personal_workspace(client)
    result = await upload_text(
        client, workspace["id"], name="refund-policy.txt", text=REFUND_TEXT, tags="policy,refund"
    )
    assert result["duplicate"] is False
    document = await wait_until_indexed(client, result["document"]["id"])
    assert document["status"] == "indexed", document.get("error_message")
    assert document["chunk_count"] >= 1
    assert document["page_count"] >= 1

    chunks = await client.get(f"/api/v1/documents/{document['id']}/chunks")
    assert chunks.status_code == 200
    payload = chunks.json()
    assert payload
    assert any("refund" in chunk["content"].lower() for chunk in payload)

    listing = await client.get(
        f"/api/v1/documents?workspace_id={workspace['id']}&search=refund"
    )
    assert listing.status_code == 200
    assert listing.json()["total"] >= 1
    assert listing.json()["items"][0]["status"] == "indexed"

    tags = await client.get(f"/api/v1/documents/tags?workspace_id={workspace['id']}")
    assert "refund" in tags.json()

    jobs = await client.get(f"/api/v1/documents/{document['id']}/jobs")
    assert jobs.status_code == 200
    assert any(job["status"] == "succeeded" for job in jobs.json())


async def test_duplicate_upload_is_detected(client):
    await register(client)
    workspace = await personal_workspace(client)
    first = await upload_text(client, workspace["id"], name="dup.txt", text="Identical bytes")
    await wait_until_indexed(client, first["document"]["id"])

    second = await upload_text(client, workspace["id"], name="dup-copy.txt", text="Identical bytes")
    assert second["duplicate"] is True
    assert second["document"]["id"] == first["document"]["id"]

    listing = await client.get(f"/api/v1/documents?workspace_id={workspace['id']}")
    assert listing.json()["total"] == 1


async def test_invalid_uploads_are_rejected(client):
    await register(client)
    workspace = await personal_workspace(client)

    unsupported = await client.post(
        "/api/v1/documents/upload",
        data={"workspace_id": workspace["id"]},
        files={"files": ("malware.exe", b"MZ...", "application/octet-stream")},
    )
    assert unsupported.status_code == 415

    wrong_magic = await client.post(
        "/api/v1/documents/upload",
        data={"workspace_id": workspace["id"]},
        files={"files": ("fake.pdf", b"not really a pdf", "application/pdf")},
    )
    assert wrong_magic.status_code == 415

    empty = await client.post(
        "/api/v1/documents/upload",
        data={"workspace_id": workspace["id"]},
        files={"files": ("empty.txt", b"", "text/plain")},
    )
    assert empty.status_code == 422


async def test_uploaded_filename_is_sanitised(client):
    await register(client)
    workspace = await personal_workspace(client)
    result = await upload_text(
        client, workspace["id"], name="../../escape attempt.txt", text="path traversal"
    )
    assert result["document"]["name"] == "escape attempt.txt"
    assert result["document"]["original_filename"] == "escape attempt.txt"


async def test_delete_removes_chunks_and_vectors(client, db_session):
    await register(client)
    workspace = await personal_workspace(client)
    result = await upload_text(client, workspace["id"], name="delete-me.txt", text=REFUND_TEXT)
    document = await wait_until_indexed(client, result["document"]["id"])

    chunk_count = int(
        (
            await db_session.execute(
                select(func.count(DocumentChunk.id)).where(
                    DocumentChunk.document_id == uuid.UUID(document["id"])
                )
            )
        ).scalar_one()
    )
    point_count = int(
        (
            await db_session.execute(
                select(func.count(EmbeddingPoint.id)).where(
                    EmbeddingPoint.document_id == uuid.UUID(document["id"])
                )
            )
        ).scalar_one()
    )
    assert chunk_count >= 1
    assert point_count == chunk_count

    removed = await client.delete(f"/api/v1/documents/{document['id']}")
    assert removed.status_code == 200
    assert (await client.get(f"/api/v1/documents/{document['id']}")).status_code == 404
    assert (
        await client.get(f"/api/v1/documents/{document['id']}/chunks")
    ).status_code == 404

    remaining = int(
        (
            await db_session.execute(
                select(func.count(EmbeddingPoint.id)).where(
                    EmbeddingPoint.document_id == uuid.UUID(document["id"])
                )
            )
        ).scalar_one()
    )
    assert remaining == 0


async def test_documents_are_isolated_between_users(client, second_client):
    first = await register(client, full_name="First User")
    workspace = await personal_workspace(client)
    result = await upload_text(client, workspace["id"], name="private.txt", text="classified")
    document = await wait_until_indexed(client, result["document"]["id"])

    await register(second_client, full_name="Second User")
    response = await second_client.get(f"/api/v1/documents/{document['id']}")
    assert response.status_code == 404

    foreign_list = await second_client.get(
        f"/api/v1/documents?workspace_id={workspace['id']}"
    )
    assert foreign_list.status_code == 404
