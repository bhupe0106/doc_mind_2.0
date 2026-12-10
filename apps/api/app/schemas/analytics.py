from __future__ import annotations

import uuid
from datetime import date, datetime

from pydantic import BaseModel, Field


class OverviewStats(BaseModel):
    total_documents: int
    indexed_documents: int
    processing_documents: int
    failed_documents: int
    active_conversations: int
    total_questions: int
    storage_bytes: int
    storage_quota_bytes: int
    documents_this_week: int
    questions_this_week: int


class TypeDistributionItem(BaseModel):
    extension: str
    count: int
    size_bytes: int


class ActivityPoint(BaseModel):
    date: date
    documents: int
    questions: int


class RecentDocument(BaseModel):
    id: uuid.UUID
    name: str
    extension: str
    status: str
    size_bytes: int
    created_at: datetime


class RecentConversation(BaseModel):
    id: uuid.UUID
    title: str
    message_count: int
    updated_at: datetime


class DashboardResponse(BaseModel):
    stats: OverviewStats
    type_distribution: list[TypeDistributionItem]
    weekly_activity: list[ActivityPoint]
    recent_documents: list[RecentDocument]
    recent_conversations: list[RecentConversation]
    processing_jobs: int
    provider_health: dict


class LatencyStats(BaseModel):
    avg_ms: float
    p95_ms: float
    count: int


class UsageBreakdownItem(BaseModel):
    kind: str
    requests: int
    prompt_tokens: int
    completion_tokens: int
    avg_latency_ms: float
    failures: int


class FeedbackStats(BaseModel):
    positive: int
    negative: int
    total: int


class AnalyticsResponse(BaseModel):
    range_days: int
    total_requests: int
    failed_requests: int
    prompt_tokens: int
    completion_tokens: int
    latency: LatencyStats
    retrieval_latency: LatencyStats
    generation_latency: LatencyStats
    usage_by_kind: list[UsageBreakdownItem]
    daily_requests: list[dict]
    feedback: FeedbackStats
    processing: dict
    storage_bytes: int


class AdminUserOut(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str
    role: str
    is_active: bool
    is_verified: bool
    document_count: int
    created_at: datetime
    last_login_at: datetime | None


class AdminStats(BaseModel):
    total_users: int
    active_users: int
    total_workspaces: int
    total_documents: int
    failed_jobs: int
    pending_jobs: int
    storage_bytes: int
    requests_24h: int
    failures_24h: int


class AuditLogOut(BaseModel):
    id: uuid.UUID
    actor_id: uuid.UUID | None
    actor_email: str | None = None
    workspace_id: uuid.UUID | None
    action: str
    target_type: str | None
    target_id: str | None
    ip_address: str | None
    detail: dict
    created_at: datetime


class AdminUserUpdate(BaseModel):
    is_active: bool | None = None
    role: str | None = Field(default=None, pattern="^(user|admin)$")
