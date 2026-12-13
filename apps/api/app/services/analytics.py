"""Real analytics aggregated from database records (no fabricated metrics)."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.chat import Conversation, Message
from app.services.quotas import account_usage, user_quota_mb
from app.models.document import Document, DocumentJob
from app.models.enums import DocumentStatus, JobStatus, MessageRole
from app.models.ops import UsageLog, UserFeedback
from app.models.user import User
from app.schemas.analytics import (
    ActivityPoint,
    AnalyticsResponse,
    DashboardResponse,
    FeedbackStats,
    LatencyStats,
    OverviewStats,
    RecentConversation,
    RecentDocument,
    TypeDistributionItem,
    UsageBreakdownItem,
)


def _percentile(values: list[float], percentile: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(round((percentile / 100) * (len(ordered) - 1)))))
    return round(ordered[index], 1)


def _latency_stats(values: list[float]) -> LatencyStats:
    if not values:
        return LatencyStats(avg_ms=0.0, p95_ms=0.0, count=0)
    return LatencyStats(
        avg_ms=round(sum(values) / len(values), 1),
        p95_ms=_percentile(values, 95),
        count=len(values),
    )


async def dashboard(
    session: AsyncSession, *, user: User, workspace_id: uuid.UUID
) -> DashboardResponse:
    now = datetime.now(timezone.utc)
    week_ago = now - timedelta(days=7)

    total_documents = int(
        (await session.execute(select(func.count(Document.id)).where(Document.workspace_id == workspace_id))).scalar_one()
    )
    status_rows = (
        await session.execute(
            select(Document.status, func.count(Document.id), func.coalesce(func.sum(Document.size_bytes), 0))
            .where(Document.workspace_id == workspace_id)
            .group_by(Document.status)
        )
    ).all()
    by_status = {row[0]: {"count": int(row[1]), "bytes": int(row[2])} for row in status_rows}
    _, storage_bytes = await account_usage(session, user.id)
    indexed = by_status.get(DocumentStatus.INDEXED.value, {"count": 0})["count"]
    processing = (
        by_status.get(DocumentStatus.PROCESSING.value, {"count": 0})["count"]
        + by_status.get(DocumentStatus.PENDING.value, {"count": 0})["count"]
        + by_status.get(DocumentStatus.UPLOADING.value, {"count": 0})["count"]
    )
    failed = by_status.get(DocumentStatus.FAILED.value, {"count": 0})["count"]

    active_conversations = int(
        (
            await session.execute(
                select(func.count(Conversation.id)).where(
                    Conversation.workspace_id == workspace_id,
                    Conversation.user_id == user.id,
                    Conversation.is_archived.is_(False),
                )
            )
        ).scalar_one()
    )
    total_questions = int(
        (
            await session.execute(
                select(func.count(Message.id))
                .join(Conversation, Conversation.id == Message.conversation_id)
                .where(
                    Conversation.workspace_id == workspace_id,
                    Conversation.user_id == user.id,
                    Message.role == MessageRole.USER.value,
                )
            )
        ).scalar_one()
    )
    documents_this_week = int(
        (
            await session.execute(
                select(func.count(Document.id)).where(
                    Document.workspace_id == workspace_id, Document.created_at >= week_ago
                )
            )
        ).scalar_one()
    )
    questions_this_week = int(
        (
            await session.execute(
                select(func.count(Message.id))
                .join(Conversation, Conversation.id == Message.conversation_id)
                .where(
                    Conversation.workspace_id == workspace_id,
                    Conversation.user_id == user.id,
                    Message.role == MessageRole.USER.value,
                    Message.created_at >= week_ago,
                )
            )
        ).scalar_one()
    )

    type_rows = (
        await session.execute(
            select(Document.extension, func.count(Document.id), func.coalesce(func.sum(Document.size_bytes), 0))
            .where(Document.workspace_id == workspace_id)
            .group_by(Document.extension)
            .order_by(func.count(Document.id).desc())
        )
    ).all()

    doc_days = dict(
        (
            await session.execute(
                select(func.date(Document.created_at), func.count(Document.id))
                .where(Document.workspace_id == workspace_id, Document.created_at >= week_ago)
                .group_by(func.date(Document.created_at))
            )
        ).all()
    )
    question_days = dict(
        (
            await session.execute(
                select(func.date(Message.created_at), func.count(Message.id))
                .join(Conversation, Conversation.id == Message.conversation_id)
                .where(
                    Conversation.workspace_id == workspace_id,
                    Conversation.user_id == user.id,
                    Message.role == MessageRole.USER.value,
                    Message.created_at >= week_ago,
                )
                .group_by(func.date(Message.created_at))
            )
        ).all()
    )
    weekly: list[ActivityPoint] = []
    for offset in range(6, -1, -1):
        day = (now - timedelta(days=offset)).date()
        weekly.append(
            ActivityPoint(
                date=day,
                documents=int(doc_days.get(day.isoformat(), doc_days.get(day, 0)) or 0),
                questions=int(question_days.get(day.isoformat(), question_days.get(day, 0)) or 0),
            )
        )

    recent_documents = (
        await session.execute(
            select(Document).where(Document.workspace_id == workspace_id).order_by(Document.created_at.desc()).limit(6)
        )
    ).scalars().all()
    recent_conversations = (
        await session.execute(
            select(Conversation)
            .where(Conversation.workspace_id == workspace_id, Conversation.user_id == user.id)
            .order_by(Conversation.updated_at.desc())
            .limit(5)
        )
    ).scalars().all()

    processing_jobs = int(
        (
            await session.execute(
                select(func.count(DocumentJob.id)).where(
                    DocumentJob.workspace_id == workspace_id,
                    DocumentJob.status.in_([JobStatus.PENDING.value, JobStatus.RUNNING.value]),
                )
            )
        ).scalar_one()
    )

    from app.providers import provider_status

    return DashboardResponse(
        stats=OverviewStats(
            total_documents=total_documents,
            indexed_documents=indexed,
            processing_documents=processing,
            failed_documents=failed,
            active_conversations=active_conversations,
            total_questions=total_questions,
            storage_bytes=storage_bytes,
            storage_quota_bytes=user_quota_mb(user) * 1024 * 1024,
            documents_this_week=documents_this_week,
            questions_this_week=questions_this_week,
        ),
        type_distribution=[
            TypeDistributionItem(extension=row[0], count=int(row[1]), size_bytes=int(row[2])) for row in type_rows
        ],
        weekly_activity=weekly,
        recent_documents=[
            RecentDocument(
                id=document.id,
                name=document.name,
                extension=document.extension,
                status=document.status,
                size_bytes=document.size_bytes,
                created_at=document.created_at,
            )
            for document in recent_documents
        ],
        recent_conversations=[
            RecentConversation(
                id=conversation.id,
                title=conversation.title,
                message_count=conversation.message_count,
                updated_at=conversation.updated_at,
            )
            for conversation in recent_conversations
        ],
        processing_jobs=processing_jobs,
        provider_health=provider_status(),
    )


async def workspace_analytics(
    session: AsyncSession, *, workspace_id: uuid.UUID, user_id: uuid.UUID, range_days: int = 30
) -> AnalyticsResponse:
    since = datetime.now(timezone.utc) - timedelta(days=range_days)
    logs = (
        await session.execute(
            select(UsageLog).where(UsageLog.workspace_id == workspace_id, UsageLog.created_at >= since)
        )
    ).scalars().all()

    total_requests = len(logs)
    failed_requests = sum(1 for log in logs if not log.success)
    prompt_tokens = sum(log.prompt_tokens for log in logs)
    completion_tokens = sum(log.completion_tokens for log in logs)
    latencies = [log.latency_ms for log in logs if log.latency_ms is not None]
    retrieval = [log.retrieval_latency_ms for log in logs if log.retrieval_latency_ms is not None]
    generation = [log.generation_latency_ms for log in logs if log.generation_latency_ms is not None]

    grouped: dict[str, list[UsageLog]] = {}
    for log in logs:
        grouped.setdefault(log.kind, []).append(log)
    usage_by_kind = [
        UsageBreakdownItem(
            kind=kind,
            requests=len(items),
            prompt_tokens=sum(item.prompt_tokens for item in items),
            completion_tokens=sum(item.completion_tokens for item in items),
            avg_latency_ms=round(
                sum(item.latency_ms for item in items if item.latency_ms is not None)
                / max(1, len([item for item in items if item.latency_ms is not None])),
                1,
            ),
            failures=sum(1 for item in items if not item.success),
        )
        for kind, items in sorted(grouped.items(), key=lambda entry: len(entry[1]), reverse=True)
    ]

    daily_rows = (
        await session.execute(
            select(func.date(UsageLog.created_at), func.count(UsageLog.id), func.sum(UsageLog.prompt_tokens + UsageLog.completion_tokens))
            .where(UsageLog.workspace_id == workspace_id, UsageLog.created_at >= since)
            .group_by(func.date(UsageLog.created_at))
            .order_by(func.date(UsageLog.created_at))
        )
    ).all()
    daily_requests = [
        {"date": str(row[0]), "requests": int(row[1]), "tokens": int(row[2] or 0)} for row in daily_rows
    ]

    feedback_rows = (
        await session.execute(
            select(UserFeedback.rating, func.count(UserFeedback.id))
            .join(Message, Message.id == UserFeedback.message_id)
            .join(Conversation, Conversation.id == Message.conversation_id)
            .where(Conversation.workspace_id == workspace_id)
            .group_by(UserFeedback.rating)
        )
    ).all()
    positive = sum(int(row[1]) for row in feedback_rows if row[0] == 1)
    negative = sum(int(row[1]) for row in feedback_rows if row[0] == -1)

    processing_rows = (
        await session.execute(
            select(Document.processing_finished_at, Document.processing_started_at, Document.status).where(
                Document.workspace_id == workspace_id
            )
        )
    ).all()
    durations = []
    for finished, started, _status in processing_rows:
        if finished and started:
            durations.append((finished - started).total_seconds() * 1000)
    processing = {
        "documents": len(processing_rows),
        "indexed": sum(1 for row in processing_rows if row[2] == DocumentStatus.INDEXED.value),
        "failed": sum(1 for row in processing_rows if row[2] == DocumentStatus.FAILED.value),
        "avg_processing_ms": round(sum(durations) / len(durations), 1) if durations else 0.0,
        "p95_processing_ms": _percentile(durations, 95),
        "samples": len(durations),
    }

    storage_bytes = int(
        (
            await session.execute(
                select(func.coalesce(func.sum(Document.size_bytes), 0)).where(Document.workspace_id == workspace_id)
            )
        ).scalar_one()
    )

    return AnalyticsResponse(
        range_days=range_days,
        total_requests=total_requests,
        failed_requests=failed_requests,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        latency=_latency_stats(latencies),
        retrieval_latency=_latency_stats(retrieval),
        generation_latency=_latency_stats(generation),
        usage_by_kind=usage_by_kind,
        daily_requests=daily_requests,
        feedback=FeedbackStats(positive=positive, negative=negative, total=positive + negative),
        processing=processing,
        storage_bytes=storage_bytes,
    )
