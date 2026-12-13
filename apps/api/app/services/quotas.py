"""Account-wide upload quotas, serialized reservations and usage reporting."""

from __future__ import annotations

import asyncio
import uuid
from contextlib import asynccontextmanager
from weakref import WeakKeyDictionary

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.document import Document
from app.models.user import User

# PostgreSQL advisory lock shared by every API replica using this database.
# Keep this key stable across processes and releases.
_QUOTA_LOCK_KEY = 0x444F434D494E44
_local_locks: WeakKeyDictionary = WeakKeyDictionary()


@asynccontextmanager
async def quota_mutation(session: AsyncSession):
    """Serialize quota checks/reservations and destructive workspace operations.

    PostgreSQL releases the transaction-scoped lock at commit/rollback.
    SQLite's local development profile uses a single-process asyncio lock.
    Callers enter with a read-only session and commit before releasing the lock.
    """
    if session.get_bind().dialect.name == "postgresql":
        await session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": _QUOTA_LOCK_KEY})
        try:
            yield
        except BaseException:
            await session.rollback()
            raise
    else:
        loop = asyncio.get_running_loop()
        lock = _local_locks.setdefault(loop, asyncio.Lock())
        async with lock:
            # End any authentication/workspace read transaction before counting.
            await session.commit()
            try:
                yield
            except BaseException:
                await session.rollback()
                raise


def user_quota_mb(user: User) -> int:
    return max(0, min(user.storage_quota_mb, settings.max_storage_per_user_mb))


async def account_usage(session: AsyncSession, user_id: uuid.UUID) -> tuple[int, int]:
    count, size = (
        await session.execute(
            select(func.count(Document.id), func.coalesce(func.sum(Document.size_bytes), 0))
            .where(Document.uploaded_by == user_id)
        )
    ).one()
    return int(count), int(size)


async def application_usage(session: AsyncSession) -> int:
    return int(
        (await session.execute(select(func.coalesce(func.sum(Document.size_bytes), 0)))).scalar_one()
    )
