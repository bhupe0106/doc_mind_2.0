"""Shared helpers for API integration tests."""

from __future__ import annotations

import asyncio
import uuid

import httpx

PASSWORD = "Str0ngPassw0rd!"


async def register(
    client: httpx.AsyncClient,
    *,
    email: str | None = None,
    password: str = PASSWORD,
    full_name: str = "Test User",
) -> dict:
    email = email or f"user-{uuid.uuid4().hex[:12]}@docmind.dev"
    response = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "full_name": full_name},
    )
    assert response.status_code == 201, response.text
    payload = response.json()
    client.headers["Authorization"] = f"Bearer {payload['access_token']}"
    payload["email"] = email
    payload["password"] = password
    return payload


async def get_workspaces(client: httpx.AsyncClient) -> list[dict]:
    response = await client.get("/api/v1/workspaces")
    assert response.status_code == 200, response.text
    return response.json()


async def personal_workspace(client: httpx.AsyncClient) -> dict:
    workspaces = await get_workspaces(client)
    assert workspaces, "registration should provision a personal workspace"
    return next(ws for ws in workspaces if ws["is_personal"])


async def upload_file(
    client: httpx.AsyncClient,
    workspace_id: str,
    *,
    name: str,
    data: bytes,
    content_type: str,
    tags: str = "",
) -> dict:
    response = await client.post(
        "/api/v1/documents/upload",
        data={"workspace_id": workspace_id, "tags": tags},
        files={"files": (name, data, content_type)},
    )
    assert response.status_code == 201, response.text
    return response.json()[0]


async def upload_text(
    client: httpx.AsyncClient,
    workspace_id: str,
    *,
    name: str = "notes.txt",
    text: str,
    tags: str = "",
) -> dict:
    return await upload_file(
        client,
        workspace_id,
        name=name,
        data=text.encode("utf-8"),
        content_type="text/plain",
        tags=tags,
    )


def make_pdf_bytes(text: str, *, pages: int = 1) -> bytes:
    """Create a real one-or-more-page PDF so page-aware citations can be tested."""
    import pymupdf

    document = pymupdf.open()
    try:
        for index in range(pages):
            page = document.new_page()
            page.insert_textbox(
                pymupdf.Rect(50, 50, 550, 800),
                text if index == 0 else f"Page {index + 1}\n\n{text}",
                fontsize=11,
            )
        return document.tobytes()
    finally:
        document.close()


async def upload_pdf(
    client: httpx.AsyncClient, workspace_id: str, *, name: str = "report.pdf", text: str, pages: int = 1
) -> dict:
    return await upload_file(
        client,
        workspace_id,
        name=name,
        data=make_pdf_bytes(text, pages=pages),
        content_type="application/pdf",
    )


async def upload_pdf_and_index(
    client: httpx.AsyncClient, workspace_id: str, *, name: str = "report.pdf", text: str
) -> dict:
    result = await upload_pdf(client, workspace_id, name=name, text=text)
    document = await wait_until_indexed(client, result["document"]["id"])
    assert document["status"] == "indexed", document.get("error_message")
    return document


async def wait_until_indexed(
    client: httpx.AsyncClient, document_id: str, *, timeout: float = 45.0
) -> dict:
    deadline = asyncio.get_running_loop().time() + timeout
    last: dict = {}
    while asyncio.get_running_loop().time() < deadline:
        response = await client.get(f"/api/v1/documents/{document_id}")
        assert response.status_code == 200, response.text
        last = response.json()
        if last["status"] in ("indexed", "failed"):
            return last
        await asyncio.sleep(0.1)
    raise AssertionError(f"document {document_id} did not finish indexing: {last}")


async def upload_and_index(
    client: httpx.AsyncClient, workspace_id: str, *, name: str, text: str
) -> dict:
    result = await upload_text(client, workspace_id, name=name, text=text)
    document = await wait_until_indexed(client, result["document"]["id"])
    assert document["status"] == "indexed", document.get("error_message")
    return document


async def create_conversation(
    client: httpx.AsyncClient, workspace_id: str, document_ids: list[str] | None = None
) -> dict:
    response = await client.post(
        "/api/v1/conversations",
        json={"workspace_id": workspace_id, "document_ids": document_ids or []},
    )
    assert response.status_code == 201, response.text
    return response.json()


async def stream_chat(
    client: httpx.AsyncClient, conversation_id: str, content: str, *, document_ids=None
) -> list[tuple[str, dict]]:
    import json

    events: list[tuple[str, dict]] = []
    body: dict = {"content": content}
    if document_ids is not None:
        body["document_ids"] = document_ids
    async with client.stream(
        "POST", f"/api/v1/conversations/{conversation_id}/messages", json=body
    ) as response:
        assert response.status_code == 200, await response.aread()
        event_name: str | None = None
        async for line in response.aiter_lines():
            if line.startswith("event:"):
                event_name = line.split(":", 1)[1].strip()
            elif line.startswith("data:") and event_name:
                events.append((event_name, json.loads(line.split(":", 1)[1].strip())))
                event_name = None
    return events


def final_event(events: list[tuple[str, dict]]) -> dict:
    return next((data for name, data in events if name == "final"), {})


def done_event(events: list[tuple[str, dict]]) -> dict:
    return next((data for name, data in events if name == "done"), {})
