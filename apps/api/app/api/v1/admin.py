"""Administrator endpoints. Restricted to users with the admin role."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import client_ip, require_admin
from app.core.database import get_db
from app.core.errors import ForbiddenError, NotFoundError, ValidationError
from app.models.document import Document, DocumentJob
from app.models.enums import DocumentStatus, JobStatus, UserRole
from app.models.ops import AuditLog, UsageLog
from app.models.user import User
from app.models.workspace import Workspace
from app.providers import check_provider_health
from app.schemas.analytics import AdminStats, AdminUserOut, AdminUserUpdate, AuditLogOut
from app.schemas.common import MessageResponse, Page
from app.services import documents as document_service
from app.services.usage import log_audit

router = APIRouter(prefix="/admin", tags=["Admin"])


@router.get("/stats", response_model=AdminStats)
async def admin_stats(
    admin: User = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
) -> AdminStats:
    total_users = int((await session.execute(select(func.count(User.id)))).scalar_one())
    active_users = int(
        (await session.execute(select(func.count(User.id)).where(User.is_active.is_(True)))).scalar_one()
    )
    total_workspaces = int((await session.execute(select(func.count(Workspace.id)))).scalar_one())
    total_documents = int((await session.execute(select(func.count(Document.id)))).scalar_one())
    failed_jobs = int(
        (
            await session.execute(
                select(func.count(DocumentJob.id)).where(DocumentJob.status == JobStatus.FAILED.value)
            )
        ).scalar_one()
    )
    pending_jobs = int(
        (
            await session.execute(
                select(func.count(DocumentJob.id)).where(
                    DocumentJob.status.in_([JobStatus.PENDING.value, JobStatus.RUNNING.value])
                )
            )
        ).scalar_one()
    )
    storage_bytes = int(
        (await session.execute(select(func.coalesce(func.sum(Document.size_bytes), 0)))).scalar_one()
    )
    since = datetime.now(timezone.utc) - timedelta(hours=24)
    requests_24h = int(
        (
            await session.execute(select(func.count(UsageLog.id)).where(UsageLog.created_at >= since))
        ).scalar_one()
    )
    failures_24h = int(
        (
            await session.execute(
                select(func.count(UsageLog.id)).where(
                    UsageLog.created_at >= since, UsageLog.success.is_(False)
                )
            )
        ).scalar_one()
    )
    return AdminStats(
        total_users=total_users,
        active_users=active_users,
        total_workspaces=total_workspaces,
        total_documents=total_documents,
        failed_jobs=failed_jobs,
        pending_jobs=pending_jobs,
        storage_bytes=storage_bytes,
        requests_24h=requests_24h,
        failures_24h=failures_24h,
    )


@router.get("/users", response_model=Page[AdminUserOut])
async def list_users(
    search: str | None = Query(None, max_length=200),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    admin: User = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
) -> Page[AdminUserOut]:
    conditions = []
    if search:
        pattern = f"%{search.strip().lower()}%"
        conditions.append(func.lower(User.email).like(pattern) | func.lower(User.full_name).like(pattern))
    total = int(
        (await session.execute(select(func.count(User.id)).where(*conditions))).scalar_one()
    )
    rows = (
        await session.execute(
            select(User, func.count(Document.id))
            .outerjoin(Document, Document.uploaded_by == User.id)
            .where(*conditions)
            .group_by(User.id)
            .order_by(User.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).all()
    items = [
        AdminUserOut(
            id=user.id,
            email=user.email,
            full_name=user.full_name,
            role=user.role,
            is_active=user.is_active,
            is_verified=user.is_verified,
            document_count=int(document_count),
            created_at=user.created_at,
            last_login_at=user.last_login_at,
        )
        for user, document_count in rows
    ]
    return Page.build(items, total, page, page_size)


@router.patch("/users/{user_id}", response_model=AdminUserOut)
async def update_user(
    user_id: uuid.UUID,
    payload: AdminUserUpdate,
    request: Request,
    admin: User = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
) -> AdminUserOut:
    target = await session.get(User, user_id)
    if target is None:
        raise NotFoundError("User not found.")
    if target.id == admin.id and payload.is_active is False:
        raise ValidationError("You cannot deactivate your own account.")

    new_role = payload.role
    if new_role == UserRole.USER.value and target.role == UserRole.ADMIN.value:
        remaining_admins = int(
            (
                await session.execute(
                    select(func.count(User.id)).where(
                        User.role == UserRole.ADMIN.value, User.id != target.id
                    )
                )
            ).scalar_one()
        )
        if remaining_admins == 0:
            raise ForbiddenError("Cannot demote the last administrator.")
    if new_role is not None:
        target.role = new_role
    if payload.is_active is not None:
        target.is_active = payload.is_active
    await session.commit()
    await session.refresh(target)
    await log_audit(
        session,
        action="admin.user_update",
        actor_id=admin.id,
        target_type="user",
        target_id=str(target.id),
        ip_address=client_ip(request),
        detail={"role": target.role, "is_active": target.is_active},
    )
    document_count = int(
        (
            await session.execute(select(func.count(Document.id)).where(Document.uploaded_by == target.id))
        ).scalar_one()
    )
    return AdminUserOut(
        id=target.id,
        email=target.email,
        full_name=target.full_name,
        role=target.role,
        is_active=target.is_active,
        is_verified=target.is_verified,
        document_count=document_count,
        created_at=target.created_at,
        last_login_at=target.last_login_at,
    )


@router.get("/jobs")
async def list_jobs(
    status_filter: str | None = Query(None, alias="status"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    admin: User = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
) -> dict:
    conditions = []
    if status_filter:
        conditions.append(DocumentJob.status == status_filter)
    total = int(
        (await session.execute(select(func.count(DocumentJob.id)).where(*conditions))).scalar_one()
    )
    rows = (
        await session.execute(
            select(DocumentJob, Document.name, Document.status)
            .join(Document, Document.id == DocumentJob.document_id, isouter=True)
            .where(*conditions)
            .order_by(DocumentJob.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).all()
    return {
        "items": [
            {
                "id": str(job.id),
                "document_id": str(job.document_id),
                "document_name": document_name,
                "document_status": document_status,
                "job_type": job.job_type,
                "status": job.status,
                "attempts": job.attempts,
                "max_attempts": job.max_attempts,
                "error": job.error,
                "duration_ms": job.duration_ms,
                "started_at": job.started_at,
                "finished_at": job.finished_at,
                "created_at": job.created_at,
            }
            for job, document_name, document_status in rows
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": max(1, (total + page_size - 1) // page_size),
    }


@router.post("/jobs/{job_id}/retry", response_model=MessageResponse)
async def retry_job(
    job_id: uuid.UUID,
    request: Request,
    admin: User = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
) -> MessageResponse:
    job = await session.get(DocumentJob, job_id)
    if job is None:
        raise NotFoundError("Job not found.")
    document = await session.get(Document, job.document_id)
    if document is None:
        raise NotFoundError("The document for this job no longer exists.")
    await document_service.retry_document(session, document=document, actor=admin)
    await log_audit(
        session,
        action="admin.job_retry",
        actor_id=admin.id,
        workspace_id=job.workspace_id,
        target_type="document_job",
        target_id=str(job_id),
        ip_address=client_ip(request),
    )
    return MessageResponse(message="Re-processing queued.")


@router.get("/audit-logs", response_model=Page[AuditLogOut])
async def audit_logs(
    page: int = Query(1, ge=1),
    page_size: int = Query(30, ge=1, le=100),
    action: str | None = Query(None, max_length=80),
    admin: User = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
) -> Page[AuditLogOut]:
    conditions = []
    if action:
        conditions.append(AuditLog.action == action)
    total = int(
        (await session.execute(select(func.count(AuditLog.id)).where(*conditions))).scalar_one()
    )
    rows = (
        await session.execute(
            select(AuditLog, User.email)
            .outerjoin(User, User.id == AuditLog.actor_id)
            .where(*conditions)
            .order_by(AuditLog.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).all()
    items = []
    for log, email in rows:
        payload = AuditLogOut.model_validate(log, from_attributes=True)
        payload.actor_email = email
        items.append(payload)
    return Page.build(items, total, page, page_size)


@router.get("/storage")
async def storage_breakdown(
    admin: User = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
) -> dict:
    rows = (
        await session.execute(
            select(
                Workspace.id,
                Workspace.name,
                func.count(Document.id),
                func.coalesce(func.sum(Document.size_bytes), 0),
                func.count(Document.id).filter(Document.status == DocumentStatus.FAILED.value),
            )
            .outerjoin(Document, Document.workspace_id == Workspace.id)
            .group_by(Workspace.id, Workspace.name)
            .order_by(func.coalesce(func.sum(Document.size_bytes), 0).desc())
            .limit(100)
        )
    ).all()
    return {
        "workspaces": [
            {
                "workspace_id": str(row[0]),
                "name": row[1],
                "documents": int(row[2]),
                "bytes": int(row[3]),
                "failed_documents": int(row[4]),
            }
            for row in rows
        ],
        "total_bytes": sum(int(row[3]) for row in rows),
    }


@router.get("/provider-health")
async def provider_health(
    admin: User = Depends(require_admin),
) -> dict:
    return await check_provider_health()


@router.get("/usage")
async def usage_summary(
    days: int = Query(7, ge=1, le=90),
    admin: User = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
) -> dict:
    since = datetime.now(timezone.utc) - timedelta(days=days)
    totals = (
        await session.execute(
            select(
                func.count(UsageLog.id),
                func.count(UsageLog.id).filter(UsageLog.success.is_(False)),
                func.coalesce(func.sum(UsageLog.prompt_tokens), 0),
                func.coalesce(func.sum(UsageLog.completion_tokens), 0),
            ).where(UsageLog.created_at >= since)
        )
    ).one()
    per_kind = (
        await session.execute(
            select(UsageLog.kind, func.count(UsageLog.id))
            .where(UsageLog.created_at >= since)
            .group_by(UsageLog.kind)
            .order_by(func.count(UsageLog.id).desc())
        )
    ).all()
    top_users = (
        await session.execute(
            select(User.email, func.count(UsageLog.id))
            .join(UsageLog, UsageLog.user_id == User.id)
            .where(UsageLog.created_at >= since)
            .group_by(User.email)
            .order_by(func.count(UsageLog.id).desc())
            .limit(10)
        )
    ).all()
    return {
        "days": days,
        "requests": int(totals[0]),
        "failures": int(totals[1]),
        "prompt_tokens": int(totals[2]),
        "completion_tokens": int(totals[3]),
        "by_kind": [{"kind": row[0], "requests": int(row[1])} for row in per_kind],
        "top_users": [{"email": row[0], "requests": int(row[1])} for row in top_users],
    }
