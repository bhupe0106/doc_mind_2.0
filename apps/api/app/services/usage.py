"""Usage and audit logging helpers (best-effort, never break a request)."""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.ops import AuditLog, UsageLog

logger = logging.getLogger("docmind.usage")


async def log_usage(
    session: AsyncSession,
    *,
    kind: str,
    user_id: uuid.UUID | None,
    workspace_id: uuid.UUID | None,
    provider: str | None = None,
    model: str | None = None,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    latency_ms: float | None = None,
    retrieval_latency_ms: float | None = None,
    generation_latency_ms: float | None = None,
    success: bool = True,
    error_code: str | None = None,
    detail: dict | None = None,
) -> None:
    try:
        session.add(
            UsageLog(
                kind=kind,
                user_id=user_id,
                workspace_id=workspace_id,
                provider=provider,
                model=model,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                latency_ms=latency_ms,
                retrieval_latency_ms=retrieval_latency_ms,
                generation_latency_ms=generation_latency_ms,
                success=success,
                error_code=error_code,
                detail=detail or {},
            )
        )
        await session.commit()
    except Exception as exc:  # pragma: no cover - logging must not fail requests
        logger.warning("failed to write usage log: %s", exc)
        await session.rollback()


async def log_audit(
    session: AsyncSession,
    *,
    action: str,
    actor_id: uuid.UUID | None,
    workspace_id: uuid.UUID | None = None,
    target_type: str | None = None,
    target_id: str | None = None,
    ip_address: str | None = None,
    detail: dict | None = None,
) -> None:
    try:
        session.add(
            AuditLog(
                action=action,
                actor_id=actor_id,
                workspace_id=workspace_id,
                target_type=target_type,
                target_id=target_id,
                ip_address=ip_address,
                detail=detail or {},
            )
        )
        await session.commit()
    except Exception as exc:  # pragma: no cover
        logger.warning("failed to write audit log: %s", exc)
        await session.rollback()


def utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()
