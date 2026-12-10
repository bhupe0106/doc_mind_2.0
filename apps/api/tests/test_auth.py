"""Authentication and refresh-token lifecycle tests."""

from __future__ import annotations

import httpx
import pytest

from app.main import app
from tests.helpers import PASSWORD, get_workspaces, register


async def test_register_creates_user_and_personal_workspace(client):
    payload = await register(client, full_name="Ada Lovelace")
    assert payload["user"]["email"] == payload["email"]
    assert payload["user"]["role"] == "user"

    me = await client.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["full_name"] == "Ada Lovelace"

    workspaces = await get_workspaces(client)
    assert len(workspaces) == 1
    assert workspaces[0]["is_personal"] is True
    assert workspaces[0]["role"] == "owner"


async def test_duplicate_email_and_weak_password_rejected(client):
    first = await register(client)
    duplicate = await client.post(
        "/api/v1/auth/register",
        json={"email": first["email"], "password": PASSWORD, "full_name": "Clone"},
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "email_taken"

    weak = await client.post(
        "/api/v1/auth/register",
        json={"email": "weak@docmind.dev", "password": "alllowercase1", "full_name": "Weak"},
    )
    assert weak.status_code == 422


async def test_login_and_invalid_credentials(client):
    account = await register(client)
    client.headers.pop("Authorization", None)

    bad = await client.post(
        "/api/v1/auth/login",
        json={"email": account["email"], "password": "totally-wrong"},
    )
    assert bad.status_code == 401
    assert bad.json()["error"]["code"] == "invalid_credentials"

    good = await client.post(
        "/api/v1/auth/login",
        json={"email": account["email"], "password": account["password"]},
    )
    assert good.status_code == 200
    assert good.json()["access_token"]


async def test_protected_route_requires_token(client):
    response = await client.get("/api/v1/auth/me")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "missing_token"


async def test_refresh_rotation_invalidates_old_token(client):
    await register(client)
    old_refresh = client.cookies.get("docmind_refresh")
    assert old_refresh

    rotated = await client.post("/api/v1/auth/refresh")
    assert rotated.status_code == 200
    assert rotated.json()["access_token"]
    assert client.cookies.get("docmind_refresh") != old_refresh

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://testserver",
        cookies={"docmind_refresh": old_refresh},
    ) as replay:
        reused = await replay.post("/api/v1/auth/refresh")
    assert reused.status_code == 401


async def test_logout_revokes_refresh_token(client):
    await register(client)
    logout = await client.post("/api/v1/auth/logout")
    assert logout.status_code == 200
    after = await client.post("/api/v1/auth/refresh")
    assert after.status_code == 401


async def test_email_verification_flow(client):
    response = await client.post(
        "/api/v1/auth/register",
        json={"email": "verify-me@docmind.dev", "password": PASSWORD, "full_name": "Verify Me"},
    )
    assert response.status_code == 201
    token = response.headers.get("x-dev-verification-token")
    assert token, "development mode should expose the verification token"

    verified = await client.post("/api/v1/auth/verify-email", json={"token": token})
    assert verified.status_code == 200

    client.headers["Authorization"] = f"Bearer {response.json()['access_token']}"
    me = await client.get("/api/v1/auth/me")
    assert me.json()["is_verified"] is True

    reusable = await client.post("/api/v1/auth/verify-email", json={"token": token})
    assert reusable.status_code == 401


async def test_password_reset_flow(client):
    account = await register(client)
    client.headers.pop("Authorization", None)

    forgot = await client.post(
        "/api/v1/auth/forgot-password", json={"email": account["email"]}
    )
    assert forgot.status_code == 200
    reset_token = forgot.json().get("dev_token")
    assert reset_token

    new_password = "N3wStrongPassword!"
    reset = await client.post(
        "/api/v1/auth/reset-password",
        json={"token": reset_token, "new_password": new_password},
    )
    assert reset.status_code == 200

    old_login = await client.post(
        "/api/v1/auth/login",
        json={"email": account["email"], "password": account["password"]},
    )
    assert old_login.status_code == 401

    new_login = await client.post(
        "/api/v1/auth/login",
        json={"email": account["email"], "password": new_password},
    )
    assert new_login.status_code == 200


async def test_forgot_password_does_not_leak_unknown_accounts(client):
    response = await client.post(
        "/api/v1/auth/forgot-password", json={"email": "nobody@docmind.dev"}
    )
    assert response.status_code == 200
    assert response.json().get("dev_token") is None
