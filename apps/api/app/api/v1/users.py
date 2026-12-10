"""User profile and session management."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import client_ip, get_current_user
from app.core.database import get_db
from app.core.errors import AuthError, NotFoundError
from app.models.user import RefreshToken, User
from app.schemas.auth import (
    ChangePasswordRequest,
    SessionOut,
    UpdateProfileRequest,
    UserPublic,
)
from app.schemas.common import MessageResponse
from app.services import auth_service
from app.services.storage import get_storage
from app.services.usage import log_audit

router = APIRouter(prefix="/users", tags=["Users"])


@router.get("/me", response_model=UserPublic)
async def get_profile(user: User = Depends(get_current_user)) -> UserPublic:
    return UserPublic.model_validate(user)


@router.patch("/me", response_model=UserPublic)
async def update_profile(
    payload: UpdateProfileRequest,
    request: Request,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> UserPublic:
    if payload.full_name is not None:
        user.full_name = payload.full_name.strip()
    if payload.avatar_url is not None:
        user.avatar_url = payload.avatar_url
    await session.commit()
    await session.refresh(user)
    await log_audit(session, action="user.profile_update", actor_id=user.id, ip_address=client_ip(request))
    return UserPublic.model_validate(user)


@router.post("/me/password", response_model=MessageResponse)
async def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> MessageResponse:
    await auth_service.change_password(session, user, payload.current_password, payload.new_password)
    await log_audit(session, action="user.password_change", actor_id=user.id, ip_address=client_ip(request))
    return MessageResponse(message="Password changed. Other sessions have been signed out.")


@router.get("/me/sessions", response_model=list[SessionOut])
async def list_sessions(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> list[SessionOut]:
    rows = (
        await session.execute(
            select(RefreshToken)
            .where(RefreshToken.user_id == user.id)
            .order_by(RefreshToken.created_at.desc())
            .limit(50)
        )
    ).scalars().all()
    return [SessionOut.model_validate(row) for row in rows]


@router.delete("/me/sessions/{session_id}", response_model=MessageResponse)
async def revoke_session(
    session_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> MessageResponse:
    row = await session.get(RefreshToken, session_id)
    if row is None or row.user_id != user.id:
        raise NotFoundError("Session not found.")
    from datetime import datetime, timezone

    if row.revoked_at is None:
        row.revoked_at = datetime.now(timezone.utc)
        await session.commit()
    await log_audit(session, action="user.session_revoke", actor_id=user.id, ip_address=client_ip(request))
    return MessageResponse(message="Session revoked.")


@router.delete("/me/sessions", response_model=MessageResponse)
async def revoke_all_sessions(
    request: Request,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> MessageResponse:
    count = await auth_service.revoke_all_sessions(session, user.id)
    await log_audit(
        session,
        action="user.sessions_revoke_all",
        actor_id=user.id,
        ip_address=client_ip(request),
        detail={"count": count},
    )
    return MessageResponse(message=f"Revoked {count} session(s).")
