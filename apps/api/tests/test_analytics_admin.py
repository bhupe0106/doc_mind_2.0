"""Analytics aggregation and administrator RBAC tests."""

from __future__ import annotations

from app.models.user import User
from tests.helpers import (
    create_conversation,
    personal_workspace,
    register,
    stream_chat,
    upload_text,
    wait_until_indexed,
)


async def test_dashboard_and_workspace_analytics_reflect_real_usage(client):
    await register(client)
    workspace = await personal_workspace(client)
    result = await upload_text(
        client, workspace["id"], name="metrics.txt", text="Metrics document about revenue and refunds."
    )
    await wait_until_indexed(client, result["document"]["id"])

    conversation = await create_conversation(
        client, workspace["id"], [result["document"]["id"]]
    )
    await stream_chat(client, conversation["id"], "What does the document say about refunds?")

    dashboard = await client.get(f"/api/v1/analytics/dashboard?workspace_id={workspace['id']}")
    assert dashboard.status_code == 200, dashboard.text
    stats = dashboard.json()["stats"]
    assert stats["total_documents"] >= 1
    assert stats["indexed_documents"] >= 1

    analytics = await client.get(
        f"/api/v1/analytics/workspace?workspace_id={workspace['id']}&range_days=30"
    )
    assert analytics.status_code == 200, analytics.text
    body = analytics.json()
    assert body["total_requests"] > 0
    assert body["latency"]["count"] > 0

    providers = await client.get("/api/v1/providers/status")
    assert providers.status_code == 200
    assert "provider" in providers.json()


async def test_admin_routes_require_admin_role(client, second_client, db_session):
    account = await register(client, full_name="Admin Candidate")
    await register(second_client, full_name="Regular User")

    denied = await client.get("/api/v1/admin/stats")
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "admin_required"

    from uuid import UUID

    user = await db_session.get(User, UUID(account["user"]["id"]))
    assert user is not None
    user.role = "admin"
    await db_session.commit()

    stats = await client.get("/api/v1/admin/stats")
    assert stats.status_code == 200, stats.text
    body = stats.json()
    assert body["total_users"] >= 2
    assert body["total_workspaces"] >= 2

    users = await client.get("/api/v1/admin/users?search=Admin")
    assert users.status_code == 200
    assert users.json()["total"] >= 1

    audits = await client.get("/api/v1/admin/audit-logs?limit=10")
    assert audits.status_code == 200
