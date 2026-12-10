"""Redis cache with graceful in-memory fallback. All keys are namespaced."""

from __future__ import annotations

import json
import logging
import time
from typing import Any

from app.core.config import settings

logger = logging.getLogger("docmind.cache")


class _MemoryCache:
    def __init__(self) -> None:
        self._store: dict[str, tuple[float, str]] = {}

    def get(self, key: str) -> str | None:
        item = self._store.get(key)
        if not item:
            return None
        expires, value = item
        if expires and expires < time.time():
            self._store.pop(key, None)
            return None
        return value

    def set(self, key: str, value: str, ttl: int) -> None:
        self._store[key] = (time.time() + ttl if ttl else 0, value)

    def delete_prefix(self, prefix: str) -> None:
        for key in [k for k in self._store if k.startswith(prefix)]:
            self._store.pop(key, None)


_memory = _MemoryCache()
_redis: Any = None
_redis_checked = False


async def _get_redis() -> Any:
    global _redis, _redis_checked
    if _redis_checked:
        return _redis
    _redis_checked = True
    if not settings.cache_enabled:
        return None
    try:
        import redis.asyncio as aioredis

        client = aioredis.from_url(settings.redis_url, encoding="utf-8", decode_responses=True)
        await client.ping()
        _redis = client
        logger.info("Redis cache connected")
    except Exception as exc:  # pragma: no cover - depends on environment
        logger.warning("Redis unavailable, using in-process cache: %s", exc)
        _redis = None
    return _redis


def user_cache_key(user_id: str, *parts: str) -> str:
    return "docmind:u:" + ":".join([user_id, *parts])


async def cache_get_json(key: str) -> Any | None:
    redis = await _get_redis()
    raw = await redis.get(key) if redis else _memory.get(key)
    if raw is None:
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return None


async def cache_set_json(key: str, value: Any, ttl: int = 60) -> None:
    raw = json.dumps(value, default=str)
    redis = await _get_redis()
    if redis:
        await redis.set(key, raw, ex=ttl)
    else:
        _memory.set(key, raw, ttl)


async def cache_invalidate_prefix(prefix: str) -> None:
    redis = await _get_redis()
    if redis:
        async for key in redis.scan_iter(match=f"{prefix}*", count=200):
            await redis.delete(key)
    _memory.delete_prefix(prefix)


async def cache_clear_all() -> None:
    redis = await _get_redis()
    if redis:
        await redis.flushdb()
    _memory.delete_prefix("docmind:")
