"""Authentication domain services."""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.errors import AuthError, ConflictError, ForbiddenError, NotFoundError
from app.core.security import (
    create_access_token,
    generate_opaque_token,
    hash_password,
    hash_token,
    is_expired,
    verify_password,
)
from app.models.enums import WorkspaceRole
from app.models.user import (
    EmailVerificationToken,
    PasswordResetToken,
    RefreshToken,
    User,
)
from app.models.workspace import Workspace, WorkspaceMember
from app.services.email import password_reset_email, send_email, verification_email

logger = logging.getLogger("docmind.auth")


def normalise_email(email: str) -> str:
    return email.strip().lower()


async def create_user(
    session: AsyncSession,
    *,
    email: str,
    password: str,
    full_name: str,
    is_verified: bool = False,
    role: str = "user",
) -> User:
    email = normalise_email(email)
    existing = (await session.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if existing:
        raise ConflictError("An account with this email already exists.", code="email_taken")
    user = User(
        email=email,
        hashed_password=hash_password(password),
        full_name=full_name.strip(),
        is_verified=is_verified,
        role=role,
        storage_quota_mb=settings.max_storage_per_user_mb,
    )
    session.add(user)
    await session.flush()
    workspace = Workspace(
        name=f"{user.full_name.split(' ')[0]}'s Workspace" if user.full_name else "Personal Workspace",
        description="Your personal workspace",
        owner_id=user.id,
        is_personal=True,
    )
    session.add(workspace)
    await session.flush()
    session.add(
        WorkspaceMember(
            workspace_id=workspace.id,
            user_id=user.id,
            role=WorkspaceRole.OWNER.value,
            invited_by=user.id,
        )
    )
    await session.commit()
    await session.refresh(user)
    return user


async def authenticate(session: AsyncSession, *, email: str, password: str) -> User:
    email = normalise_email(email)
    user = (await session.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if not user or not verify_password(password, user.hashed_password):
        raise AuthError("Invalid email or password.", code="invalid_credentials")
    if not user.is_active:
        raise ForbiddenError("This account has been deactivated.", code="account_disabled")
    if settings.require_email_verification and not user.is_verified:
        raise ForbiddenError("Please verify your email address before signing in.", code="email_not_verified")
    user.last_login_at = datetime.now(timezone.utc)
    await session.commit()
    return user


async def issue_refresh_token(
    session: AsyncSession,
    user: User,
    *,
    user_agent: str | None,
    ip_address: str | None,
    family_id: uuid.UUID | None = None,
) -> tuple[str, RefreshToken]:
    raw = generate_opaque_token()
    token = RefreshToken(
        user_id=user.id,
        token_hash=hash_token(raw),
        family_id=family_id or uuid.uuid4(),
        expires_at=datetime.now(timezone.utc) + timedelta(days=settings.refresh_token_expire_days),
        user_agent=(user_agent or "")[:400] or None,
        ip_address=ip_address,
    )
    session.add(token)
    await session.commit()
    await session.refresh(token)
    return raw, token


async def rotate_refresh_token(
    session: AsyncSession,
    raw_token: str,
    *,
    user_agent: str | None,
    ip_address: str | None,
) -> tuple[User, str, RefreshToken]:
    hashed = hash_token(raw_token)
    token = (
        await session.execute(select(RefreshToken).where(RefreshToken.token_hash == hashed))
    ).scalar_one_or_none()
    if token is None:
        raise AuthError("Refresh token is invalid.", code="invalid_refresh_token")
    if token.revoked_at is not None:
        # Re-use of a rotated token implies theft: revoke the whole family.
        await session.execute(
            update(RefreshToken)
            .where(RefreshToken.family_id == token.family_id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=datetime.now(timezone.utc))
        )
        await session.commit()
        logger.warning("refresh token reuse detected for user_id=%s", token.user_id)
        raise AuthError("Refresh token was already used. Please sign in again.", code="refresh_reuse")
    if is_expired(token.expires_at):
        raise AuthError("Refresh token expired. Please sign in again.", code="refresh_expired")

    user = await session.get(User, token.user_id)
    if user is None or not user.is_active:
        raise AuthError("Account is unavailable.", code="account_unavailable")

    new_raw, new_token = await issue_refresh_token(
        session, user, user_agent=user_agent, ip_address=ip_address, family_id=token.family_id
    )
    token.revoked_at = datetime.now(timezone.utc)
    token.replaced_by_hash = new_token.token_hash
    await session.commit()
    return user, new_raw, new_token


async def revoke_refresh_token(session: AsyncSession, raw_token: str) -> None:
    hashed = hash_token(raw_token)
    token = (
        await session.execute(select(RefreshToken).where(RefreshToken.token_hash == hashed))
    ).scalar_one_or_none()
    if token and token.revoked_at is None:
        token.revoked_at = datetime.now(timezone.utc)
        await session.commit()


async def revoke_all_sessions(session: AsyncSession, user_id: uuid.UUID) -> int:
    result = await session.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=datetime.now(timezone.utc))
    )
    await session.commit()
    return int(result.rowcount or 0)


def build_access_token(user: User) -> tuple[str, int]:
    return create_access_token(user_id=user.id, role=user.role)


async def create_email_verification(session: AsyncSession, user: User) -> str:
    raw = generate_opaque_token()
    session.add(
        EmailVerificationToken(
            user_id=user.id,
            token_hash=hash_token(raw),
            expires_at=datetime.now(timezone.utc) + timedelta(hours=24),
        )
    )
    await session.commit()
    link = f"{settings.frontend_url}/verify-email?token={raw}"
    subject, html = verification_email(link)
    await send_email(user.email, subject, html)
    return raw


async def verify_email_token(session: AsyncSession, raw: str) -> User:
    token = (
        await session.execute(
            select(EmailVerificationToken).where(EmailVerificationToken.token_hash == hash_token(raw))
        )
    ).scalar_one_or_none()
    if token is None or token.used_at is not None:
        raise AuthError("Verification link is invalid or already used.", code="invalid_verification_token")
    if is_expired(token.expires_at):
        raise AuthError("Verification link has expired.", code="verification_expired")
    user = await session.get(User, token.user_id)
    if user is None:
        raise NotFoundError("Account not found.")
    user.is_verified = True
    token.used_at = datetime.now(timezone.utc)
    await session.commit()
    return user


async def create_password_reset(session: AsyncSession, email: str) -> str | None:
    user = (
        await session.execute(select(User).where(User.email == normalise_email(email)))
    ).scalar_one_or_none()
    if user is None or not user.is_active:
        # Do not reveal account existence.
        return None
    raw = generate_opaque_token()
    session.add(
        PasswordResetToken(
            user_id=user.id,
            token_hash=hash_token(raw),
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=60),
        )
    )
    await session.commit()
    link = f"{settings.frontend_url}/reset-password?token={raw}"
    subject, html = password_reset_email(link)
    await send_email(user.email, subject, html)
    return raw


async def reset_password(session: AsyncSession, raw: str, new_password: str) -> User:
    token = (
        await session.execute(
            select(PasswordResetToken).where(PasswordResetToken.token_hash == hash_token(raw))
        )
    ).scalar_one_or_none()
    if token is None or token.used_at is not None:
        raise AuthError("Reset link is invalid or already used.", code="invalid_reset_token")
    if is_expired(token.expires_at):
        raise AuthError("Reset link has expired.", code="reset_expired")
    user = await session.get(User, token.user_id)
    if user is None:
        raise NotFoundError("Account not found.")
    user.hashed_password = hash_password(new_password)
    token.used_at = datetime.now(timezone.utc)
    await revoke_all_sessions(session, user.id)
    await session.commit()
    return user


async def change_password(
    session: AsyncSession, user: User, current_password: str, new_password: str
) -> None:
    if not verify_password(current_password, user.hashed_password):
        raise AuthError("Current password is incorrect.", code="invalid_password")
    user.hashed_password = hash_password(new_password)
    await revoke_all_sessions(session, user.id)
    await session.commit()
