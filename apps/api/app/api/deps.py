"""Shared FastAPI dependencies: authentication, RBAC, workspace access."""

from __future__ import annotations

import uuid

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.errors import AuthError, ForbiddenError, NotFoundError
from app.core.security import decode_access_token
from app.models.enums import UserRole, WorkspaceRole
from app.models.user import User
from app.models.workspace import Workspace, WorkspaceMember

bearer_scheme = HTTPBearer(auto_error=False)

ROLE_RANK = {WorkspaceRole.VIEWER.value: 1, WorkspaceRole.EDITOR.value: 2, WorkspaceRole.OWNER.value: 3}


async def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    session: AsyncSession = Depends(get_db),
) -> User:
    if credentials is None or not credentials.credentials:
        raise AuthError("Authentication required.", code="missing_token")
    payload = decode_access_token(credentials.credentials)
    try:
        user_id = uuid.UUID(str(payload.get("sub")))
    except (ValueError, TypeError) as exc:
        raise AuthError("Invalid token subject.", code="invalid_token") from exc
    user = await session.get(User, user_id)
    if user is None:
        raise AuthError("Account not found.", code="invalid_token")
    if not user.is_active:
        raise ForbiddenError("This account has been deactivated.", code="account_disabled")
    request.state.user_id = str(user.id)
    return user


async def require_admin(user: User = Depends(get_current_user)) -> User:
    if user.role != UserRole.ADMIN.value:
        raise ForbiddenError("Administrator access required.", code="admin_required")
    return user


class WorkspaceAccess:
    def __init__(self, workspace: Workspace, role: str) -> None:
        self.workspace = workspace
        self.role = role

    @property
    def can_edit(self) -> bool:
        return ROLE_RANK.get(self.role, 0) >= ROLE_RANK[WorkspaceRole.EDITOR.value]

    @property
    def is_owner(self) -> bool:
        return self.role == WorkspaceRole.OWNER.value


async def get_workspace_access(
    session: AsyncSession,
    user: User,
    workspace_id: uuid.UUID,
    *,
    minimum_role: str = WorkspaceRole.VIEWER.value,
) -> WorkspaceAccess:
    workspace = await session.get(Workspace, workspace_id)
    if workspace is None:
        raise NotFoundError("Workspace not found.")
    membership = (
        await session.execute(
            select(WorkspaceMember).where(
                WorkspaceMember.workspace_id == workspace_id,
                WorkspaceMember.user_id == user.id,
            )
        )
    ).scalar_one_or_none()
    if membership is not None:
        role = membership.role
    elif workspace.owner_id == user.id:
        role = WorkspaceRole.OWNER.value
    elif user.role == UserRole.ADMIN.value:
        role = WorkspaceRole.OWNER.value  # admins can inspect for support, audited
    else:
        # Do not disclose existence of workspaces the user cannot access.
        raise NotFoundError("Workspace not found.")

    if ROLE_RANK.get(role, 0) < ROLE_RANK[minimum_role]:
        raise ForbiddenError("You do not have permission to perform this action in this workspace.")
    return WorkspaceAccess(workspace=workspace, role=role)


def client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()[:64]
    return (request.client.host if request.client else "unknown")[:64]
