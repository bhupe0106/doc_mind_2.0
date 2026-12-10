"""Workspace membership, RBAC and cross-tenant isolation tests."""

from __future__ import annotations

from tests.helpers import get_workspaces, personal_workspace, register, upload_text


async def test_workspace_creation_and_membership(client, second_client):
    await register(client, full_name="Alice Owner")
    owner_workspace = await personal_workspace(client)

    created = await client.post(
        "/api/v1/workspaces", json={"name": "Research Team", "description": "Shared library"}
    )
    assert created.status_code == 201
    workspace = created.json()
    assert workspace["role"] == "owner"
    assert workspace["member_count"] == 1
    assert workspace["is_personal"] is False

    member_account = await register(second_client, full_name="Bob Viewer")
    invite = await client.post(
        f"/api/v1/workspaces/{workspace['id']}/members",
        json={"email": member_account["email"], "role": "viewer"},
    )
    assert invite.status_code == 201, invite.text
    member = invite.json()
    assert member["role"] == "viewer"

    # The invited user sees the workspace with their own role.
    listing = await get_workspaces(second_client)
    shared = next(item for item in listing if item["id"] == workspace["id"])
    assert shared["role"] == "viewer"

    # Viewers cannot mutate workspace content.
    denied_upload = await second_client.post(
        "/api/v1/documents/upload",
        data={"workspace_id": workspace["id"]},
        files={"files": ("viewer.txt", b"no write access", "text/plain")},
    )
    assert denied_upload.status_code == 403

    denied_folder = await second_client.post(
        f"/api/v1/workspaces/{workspace['id']}/folders", json={"name": "Nope"}
    )
    assert denied_folder.status_code == 403

    denied_invite = await second_client.post(
        f"/api/v1/workspaces/{workspace['id']}/members",
        json={"email": "someone@docmind.dev", "role": "viewer"},
    )
    assert denied_invite.status_code == 403

    # Owner promotes the viewer to editor; uploads now succeed.
    promoted = await client.patch(
        f"/api/v1/workspaces/{workspace['id']}/members/{member['id']}",
        json={"role": "editor"},
    )
    assert promoted.status_code == 200
    allowed = await upload_text(
        second_client, workspace["id"], name="editor.txt", text="Editor can upload now."
    )
    assert allowed["duplicate"] is False

    # Cross-tenant access to the owner's personal workspace must 404, not 403.
    cross = await second_client.get(f"/api/v1/workspaces/{owner_workspace['id']}")
    assert cross.status_code == 404


async def test_folders_and_activity(client):
    await register(client)
    workspace = await personal_workspace(client)

    folder = await client.post(
        f"/api/v1/workspaces/{workspace['id']}/folders", json={"name": "Contracts"}
    )
    assert folder.status_code == 201
    folder_id = folder.json()["id"]

    listed = await client.get(f"/api/v1/workspaces/{workspace['id']}/folders")
    assert listed.status_code == 200
    assert any(item["id"] == folder_id for item in listed.json())

    activity = await client.get(f"/api/v1/workspaces/{workspace['id']}/activity")
    assert activity.status_code == 200
    actions = {item["action"] for item in activity.json()}
    assert "folder.create" in actions

    deleted = await client.delete(f"/api/v1/workspaces/{workspace['id']}/folders/{folder_id}")
    assert deleted.status_code == 200


async def test_workspace_delete_is_owner_only(client, second_client):
    await register(client, full_name="Owner One")
    workspace_response = await client.post(
        "/api/v1/workspaces", json={"name": "Temporary", "description": ""}
    )
    workspace_id = workspace_response.json()["id"]

    account = await register(second_client, full_name="Second User")
    await client.post(
        f"/api/v1/workspaces/{workspace_id}/members",
        json={"email": account["email"], "role": "editor"},
    )
    denied = await second_client.delete(f"/api/v1/workspaces/{workspace_id}")
    assert denied.status_code == 403

    removed = await client.delete(f"/api/v1/workspaces/{workspace_id}")
    assert removed.status_code == 200
    assert (await client.get(f"/api/v1/workspaces/{workspace_id}")).status_code == 404


async def test_personal_workspace_cannot_be_deleted(client):
    await register(client)
    workspace = await personal_workspace(client)
    response = await client.delete(f"/api/v1/workspaces/{workspace['id']}")
    assert response.status_code == 422
