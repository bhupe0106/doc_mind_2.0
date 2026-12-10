"""Authentication endpoints."""

from __future__ import annotations

import logging
import secrets
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

import httpx
import jwt
from fastapi import APIRouter, Depends, Request, Response, status
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import client_ip, get_current_user
from app.core.config import settings
from app.core.cookies import REFRESH_COOKIE, clear_refresh_cookie, set_refresh_cookie
from app.core.database import get_db
from app.core.errors import AuthError, ProviderError
from app.core.rate_limit import enforce_rate_limit
from app.core.security import JWT_ALGORITHM, JWT_AUDIENCE, JWT_ISSUER
from app.models.user import User
from app.schemas.auth import (
    AuthActionResponse,
    ForgotPasswordRequest,
    LoginRequest,
    RefreshResponse,
    RegisterRequest,
    ResetPasswordRequest,
    TokenResponse,
    UserPublic,
    VerifyEmailRequest,
)
from app.schemas.common import MessageResponse
from app.services import auth_service
from app.services.usage import log_audit

logger = logging.getLogger("docmind.auth.routes")
router = APIRouter(prefix="/auth", tags=["Authentication"])


def _auth_response(user: User, access_token: str, expires_in: int) -> TokenResponse:
    return TokenResponse(
        access_token=access_token,
        expires_in=expires_in,
        user=UserPublic.model_validate(user),
    )


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def register(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_db),
) -> TokenResponse:
    await enforce_rate_limit(f"register:{client_ip(request)}", 10)
    user = await auth_service.create_user(
        session,
        email=payload.email,
        password=payload.password,
        full_name=payload.full_name,
    )
    raw_refresh, token = await auth_service.issue_refresh_token(
        session,
        user,
        user_agent=request.headers.get("user-agent"),
        ip_address=client_ip(request),
    )
    set_refresh_cookie(response, raw_refresh, token.expires_at)
    access, expires_in = auth_service.build_access_token(user)
    verification = await auth_service.create_email_verification(session, user)
    await log_audit(
        session,
        action="auth.register",
        actor_id=user.id,
        ip_address=client_ip(request),
        target_type="user",
        target_id=str(user.id),
    )
    result = _auth_response(user, access, expires_in)
    if settings.app_env == "development" and not settings.smtp_host:
        # Development affordance so the flow is testable without SMTP.
        response.headers["X-Dev-Verification-Token"] = verification
    return result


@router.post("/login", response_model=TokenResponse)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_db),
) -> TokenResponse:
    ip = client_ip(request)
    await enforce_rate_limit(f"login:{ip}", 20)
    user = await auth_service.authenticate(session, email=payload.email, password=payload.password)
    raw_refresh, token = await auth_service.issue_refresh_token(
        session, user, user_agent=request.headers.get("user-agent"), ip_address=ip
    )
    set_refresh_cookie(response, raw_refresh, token.expires_at)
    access, expires_in = auth_service.build_access_token(user)
    await log_audit(
        session,
        action="auth.login",
        actor_id=user.id,
        ip_address=ip,
        target_type="user",
        target_id=str(user.id),
    )
    return _auth_response(user, access, expires_in)


@router.post("/refresh", response_model=RefreshResponse)
async def refresh(
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_db),
) -> RefreshResponse:
    raw = request.cookies.get(REFRESH_COOKIE)
    if not raw:
        raise AuthError("No refresh token cookie present.", code="missing_refresh_token")
    user, new_raw, token = await auth_service.rotate_refresh_token(
        session,
        raw,
        user_agent=request.headers.get("user-agent"),
        ip_address=client_ip(request),
    )
    set_refresh_cookie(response, new_raw, token.expires_at)
    access, expires_in = auth_service.build_access_token(user)
    return RefreshResponse(access_token=access, expires_in=expires_in)


@router.post("/logout", response_model=MessageResponse)
async def logout(
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_db),
) -> MessageResponse:
    raw = request.cookies.get(REFRESH_COOKIE)
    if raw:
        await auth_service.revoke_refresh_token(session, raw)
    clear_refresh_cookie(response)
    return MessageResponse(message="Signed out.")


@router.get("/me", response_model=UserPublic)
async def me(user: User = Depends(get_current_user)) -> UserPublic:
    return UserPublic.model_validate(user)


@router.post("/verify-email", response_model=MessageResponse)
async def verify_email(
    payload: VerifyEmailRequest,
    session: AsyncSession = Depends(get_db),
) -> MessageResponse:
    user = await auth_service.verify_email_token(session, payload.token)
    await log_audit(
        session, action="auth.email_verified", actor_id=user.id, target_type="user", target_id=str(user.id)
    )
    return MessageResponse(message="Email verified. You can now sign in.")


@router.post("/resend-verification", response_model=AuthActionResponse)
async def resend_verification(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> AuthActionResponse:
    if user.is_verified:
        return AuthActionResponse(message="Email is already verified.")
    token = await auth_service.create_email_verification(session, user)
    return AuthActionResponse(
        message="Verification email sent." if settings.smtp_host else "SMTP is not configured; token returned for development.",
        dev_token=token if settings.app_env == "development" else None,
    )


@router.post("/forgot-password", response_model=AuthActionResponse)
async def forgot_password(
    payload: ForgotPasswordRequest,
    request: Request,
    session: AsyncSession = Depends(get_db),
) -> AuthActionResponse:
    await enforce_rate_limit(f"forgot:{client_ip(request)}", 10)
    token = await auth_service.create_password_reset(session, payload.email)
    return AuthActionResponse(
        message="If an account exists for that address, a reset link has been sent.",
        dev_token=token if (settings.app_env == "development" and token) else None,
    )


@router.post("/reset-password", response_model=MessageResponse)
async def reset_password(
    payload: ResetPasswordRequest,
    request: Request,
    session: AsyncSession = Depends(get_db),
) -> MessageResponse:
    await enforce_rate_limit(f"reset:{client_ip(request)}", 20)
    user = await auth_service.reset_password(session, payload.token, payload.new_password)
    await log_audit(
        session, action="auth.password_reset", actor_id=user.id, target_type="user", target_id=str(user.id)
    )
    return MessageResponse(message="Password updated. Please sign in with your new password.")


# --- Google OAuth (optional) -------------------------------------------------


def _google_configured() -> bool:
    return bool(settings.google_client_id and settings.google_client_secret)


def _oauth_state() -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {
            "nonce": secrets.token_urlsafe(16),
            "type": "oauth_state",
            "iss": JWT_ISSUER,
            "aud": JWT_AUDIENCE,
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(minutes=10)).timestamp()),
        },
        settings.resolved_secret_key(),
        algorithm=JWT_ALGORITHM,
    )


@router.get("/google/login")
async def google_login() -> dict:
    if not _google_configured():
        raise ProviderError(
            "Google OAuth is not configured. Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET.",
            code="google_not_configured",
        )
    params = {
        "client_id": settings.google_client_id,
        "redirect_uri": settings.google_redirect_uri,
        "response_type": "code",
        "scope": "openid email profile",
        "state": _oauth_state(),
        "access_type": "offline",
        "prompt": "select_account",
    }
    return {"authorization_url": "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode(params)}


@router.get("/google/callback")
async def google_callback(
    code: str,
    state: str,
    request: Request,
    session: AsyncSession = Depends(get_db),
):  # type: ignore[no-untyped-def]
    if not _google_configured():
        raise ProviderError("Google OAuth is not configured.", code="google_not_configured")
    try:
        jwt.decode(
            state,
            settings.resolved_secret_key(),
            algorithms=[JWT_ALGORITHM],
            audience=JWT_AUDIENCE,
            issuer=JWT_ISSUER,
        )
    except jwt.PyJWTError as exc:
        raise AuthError("OAuth state is invalid or expired.", code="invalid_oauth_state") from exc

    async with httpx.AsyncClient(timeout=20) as client:
        token_response = await client.post(
            "https://oauth2.googleapis.com/token",
            data={
                "code": code,
                "client_id": settings.google_client_id,
                "client_secret": settings.google_client_secret,
                "redirect_uri": settings.google_redirect_uri,
                "grant_type": "authorization_code",
            },
        )
        if token_response.status_code >= 400:
            raise AuthError("Google token exchange failed.", code="oauth_exchange_failed")
        tokens = token_response.json()
        userinfo = await client.get(
            "https://openidconnect.googleapis.com/v1/userinfo",
            headers={"Authorization": f"Bearer {tokens.get('access_token', '')}"},
        )
        if userinfo.status_code >= 400:
            raise AuthError("Unable to read Google profile.", code="oauth_profile_failed")
        profile = userinfo.json()

    email = auth_service.normalise_email(profile.get("email", ""))
    if not email:
        raise AuthError("Google account did not return an email address.", code="oauth_missing_email")
    user = (await session.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if user is None:
        user = await auth_service.create_user(
            session,
            email=email,
            password=secrets.token_urlsafe(32),
            full_name=profile.get("name") or email.split("@")[0],
            is_verified=True,
        )
    user.google_id = str(profile.get("sub") or user.google_id or "")
    user.is_verified = True
    if not user.avatar_url and profile.get("picture"):
        user.avatar_url = profile["picture"]
    await session.commit()

    raw_refresh, token = await auth_service.issue_refresh_token(
        session, user, user_agent=request.headers.get("user-agent"), ip_address=client_ip(request)
    )
    await log_audit(session, action="auth.google_login", actor_id=user.id, ip_address=client_ip(request))
    redirect = RedirectResponse(f"{settings.frontend_url}/auth/callback", status_code=302)
    set_refresh_cookie(redirect, raw_refresh, token.expires_at)
    return redirect
