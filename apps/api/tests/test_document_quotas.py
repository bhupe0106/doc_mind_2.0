"""Quota enforcement against the real HTTP API, database and local storage."""

from __future__ import annotations

import asyncio

import pytest

from app.core.config import settings
from app.services import documents
from tests.helpers import personal_workspace, register, upload_text


@pytest.fixture(autouse=True)
def no_ingestion(monkeypatch):
    # The tests exercise reservation/storage, not expensive document parsing.
    async def enqueue(*args):
        return "quota-test"

    monkeypatch.setattr(documents, "enqueue_ingestion", enqueue)


async def post_file(client, workspace_id, name, content):
    return await client.post(
        "/api/v1/documents/upload",
        data={"workspace_id": workspace_id},
        files={"files": (name, content, "text/plain")},
    )


async def quota(client):
    response = await client.get("/api/v1/documents/quota")
    assert response.status_code == 200, response.text
    return response.json()


async def test_account_document_limit_across_workspaces_and_duplicate(client, monkeypatch):
    monkeypatch.setattr(settings, "max_documents_per_user", 5)
    await register(client)
    workspace = await personal_workspace(client)
    created = await client.post("/api/v1/workspaces", json={"name": "Other workspace"})
    assert created.status_code == 201
    other = created.json()["id"]

    ids = []
    for i in range(5):
        result = await upload_text(client, workspace["id"] if i < 3 else other,
                                   name=f"doc-{i}.txt", text=f"Text {i}")
        ids.append(result["document"]["id"])
    assert (await quota(client))["used_documents"] == 5
    duplicate = await upload_text(client, workspace["id"], name="duplicate.txt", text="Text 0")
    assert duplicate["duplicate"] is True
    assert duplicate["document"]["id"] == ids[0]
    rejected = await post_file(client, other, "sixth.txt", b"Sixth document")
    assert rejected.status_code == 413
    assert rejected.json()["error"]["code"] == "document_limit_exceeded"

    assert (await client.delete(f"/api/v1/documents/{ids[0]}")).status_code == 200
    assert (await quota(client))["used_documents"] == 4
    assert (await post_file(client, other, "sixth.txt", b"Sixth document")).status_code == 201


async def test_file_size_limit(client, monkeypatch):
    monkeypatch.setattr(settings, "max_upload_size_mb", 10)
    await register(client)
    workspace = await personal_workspace(client)
    response = await post_file(client, workspace["id"], "large.txt", b"x" * (10 * 1024 * 1024 + 1))
    assert response.status_code == 413
    assert (await quota(client))["used_documents"] == 0


async def test_storage_limit_at_boundary(client, monkeypatch):
    monkeypatch.setattr(settings, "max_storage_per_user_mb", 25)
    monkeypatch.setattr(settings, "max_upload_size_mb", 10)
    await register(client)
    workspace = await personal_workspace(client)
    mb = 1024 * 1024
    for i, length in enumerate((10 * mb, 10 * mb, 5 * mb)):
        response = await post_file(client, workspace["id"], f"{i}.txt", bytes([65 + i]) * length)
        assert response.status_code == 201, response.text
    assert (await quota(client))["used_storage_bytes"] == 25 * mb
    response = await post_file(client, workspace["id"], "extra.txt", b"x")
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "user_storage_limit_exceeded"


async def test_global_limit_across_users_and_concurrent_requests(client, second_client, monkeypatch):
    # Use a tiny cap so the same logic can be tested without 8 GB of files.
    monkeypatch.setattr(settings, "max_total_storage_bytes", 10)
    await register(client)
    await register(second_client)
    first = await personal_workspace(client)
    second = await personal_workspace(second_client)
    responses = await asyncio.gather(
        post_file(client, first["id"], "a.txt", b"aaaaaa"),
        post_file(second_client, second["id"], "b.txt", b"bbbbbb"),
    )
    assert sorted(r.status_code for r in responses) == [201, 413]
    failed = next(r for r in responses if r.status_code == 413)
    assert failed.json()["error"]["code"] == "application_storage_limit_exceeded"
    assert (await quota(client))["used_storage_bytes"] + (await quota(second_client))["used_storage_bytes"] == 6


async def test_failed_storage_delete_preserves_quota(client, monkeypatch):
    await register(client)
    workspace = await personal_workspace(client)
    result = await upload_text(client, workspace["id"], text="Keep quota until cleanup confirmed")
    document_id = result["document"]["id"]

    async def failed_cleanup(*args):
        return {"vectors": True, "storage": False, "attempts": 3, "error": "test"}

    monkeypatch.setattr(documents, "cleanup_document_resources", failed_cleanup)
    response = await client.delete(f"/api/v1/documents/{document_id}")
    assert response.status_code == 409
    assert (await quota(client))["used_documents"] == 1
    assert (await client.get(f"/api/v1/documents/{document_id}")).status_code == 200


async def test_upload_reservation_is_released_after_confirmed_cleanup(client, monkeypatch):
    await register(client)
    workspace = await personal_workspace(client)
    storage = documents.get_storage()
    original_save = storage.save

    async def fail_after_write(key, data):
        await original_save(key, data)
        raise OSError("test upload failure")

    monkeypatch.setattr(storage, "save", fail_after_write)
    response = await post_file(client, workspace["id"], "failed.txt", b"failed upload")
    assert response.status_code == 502
    assert (await quota(client))["used_documents"] == 0
    assert (await quota(client))["used_storage_bytes"] == 0


async def test_failed_upload_cleanup_retains_reservation(client, monkeypatch):
    await register(client)
    workspace = await personal_workspace(client)
    storage = documents.get_storage()
    original_save = storage.save
    original_delete = storage.delete

    async def fail_after_write(key, data):
        await original_save(key, data)
        raise OSError("test upload failure")

    async def fail_delete(key):
        raise OSError("test cleanup failure")

    monkeypatch.setattr(storage, "save", fail_after_write)
    monkeypatch.setattr(storage, "delete", fail_delete)
    response = await post_file(client, workspace["id"], "failed.txt", b"still in storage")
    assert response.status_code == 502
    assert (await quota(client))["used_storage_bytes"] == len(b"still in storage")
    listing = await client.get(f"/api/v1/documents?workspace_id={workspace['id']}")
    document = listing.json()["items"][0]
    assert document["status"] == "failed"
    monkeypatch.setattr(storage, "delete", original_delete)
    assert (await client.delete(f"/api/v1/documents/{document['id']}")).status_code == 200
    assert (await quota(client))["used_storage_bytes"] == 0


async def test_legacy_account_limit_is_clamped(client, db_session):
    from sqlalchemy import select
    from app.models.user import User

    await register(client)
    user = (await db_session.execute(select(User))).scalar_one()
    user.storage_quota_mb = 2048
    await db_session.commit()
    assert (await quota(client))["max_storage_bytes"] == 25 * 1024 * 1024
    profile = await client.get("/api/v1/auth/me")
    assert profile.json()["storage_quota_mb"] == 25
