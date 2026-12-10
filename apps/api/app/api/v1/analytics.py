"""Analytics endpoint."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_workspace_access
from app.core.cache import cache_get_json, cache_set_json, user_cache_key
from app.core.database import get_db
from app.models.enums import WorkspaceRole
from app.models.user import User
from app.providers import check_provider_health
from app.schemas.analytics import AnalyticsResponse, DashboardResponse
from app.services.analytics import dashboard, workspace_analytics

router = APIRouter(prefix="/analytics", tags=["Analytics"])


@router.get("/dashboard", response_model=DashboardResponse)
async def get_dashboard(
    workspace_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> DashboardResponse:
    await get_workspace_access(session, user, workspace_id)
    key = user_cache_key(str(user.id), "dashboard", str(workspace_id))
    cached = await cache_get_json(key)
    if cached:
        return DashboardResponse.model_validate(cached)
    data = await dashboard(session, user=user, workspace_id=workspace_id)
    await cache_set_json(key, data.model_dump(mode="json"), ttl=15)
    return data


@router.get("/workspace", response_model=AnalyticsResponse)
async def get_workspace_analytics(
    workspace_id: uuid.UUID,
    range_days: int = Query(30, ge=1, le=365),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> AnalyticsResponse:
    await get_workspace_access(
        session, user, workspace_id, minimum_role=WorkspaceRole.VIEWER.value
    )
    key = user_cache_key(str(user.id), "analytics", str(workspace_id), str(range_days))
    cached = await cache_get_json(key)
    if cached:
        return AnalyticsResponse.model_validate(cached)
    data = await workspace_analytics(
        session, workspace_id=workspace_id, user_id=user.id, range_days=range_days
    )
    await cache_set_json(key, data.model_dump(mode="json"), ttl=20)
    return data


@router.get("/provider-health")
async def provider_health(user: User = Depends(get_current_user)) -> dict:
    return await check_provider_health()
