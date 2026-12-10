"""Rate limiting: Redis sliding window when available, in-memory deque otherwise."""

from __future__ import annotations

import time
from collections import defaultdict, deque

from app.core.config import settings
from app.core.errors import RateLimitError


class _MemoryLimiter:
    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str, limit: int, window: int = 60) -> tuple[bool, int]:
        now = time.time()
        bucket = self._hits[key]
        while bucket and bucket[0] < now - window:
            bucket.popleft()
        if len(bucket) >= limit:
            return False, max(1, int(window - (now - bucket[0])))
        bucket.append(now)
        return True, 0


class _RedisLimiter:
    def __init__(self, client) -> None:  # type: ignore[no-untyped-def]
        self._client = client

    async def check(self, key: str, limit: int, window: int = 60) -> tuple[bool, int]:
        redis_key = f"docmind:rl:{key}:{int(time.time() // window)}"
        count = await self._client.incr(redis_key)
        if count == 1:
            await self._client.expire(redis_key, window + 1)
        if count > limit:
            ttl = await self._client.ttl(redis_key)
            return False, max(1, ttl)
        return True, 0


_memory_limiter = _MemoryLimiter()


async def enforce_rate_limit(identifier: str, limit: int | None = None) -> None:
    max_requests = limit or settings.rate_limit_per_minute
    limiter = None
    try:
        from app.core.cache import _get_redis  # reuse connection management

        client = await _get_redis()
        if client is not None:
            limiter = _RedisLimiter(client)
    except Exception:
        limiter = None

    if limiter is not None:
        allowed, retry_after = await limiter.check(identifier, max_requests)
    else:
        allowed, retry_after = _memory_limiter.check(identifier, max_requests)

    if not allowed:
        raise RateLimitError(
            f"Rate limit exceeded. Retry in {retry_after}s.",
            details={"retry_after_seconds": retry_after},
        )
