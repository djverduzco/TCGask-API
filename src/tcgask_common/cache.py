"""Caché con dos implementaciones intercambiables: Redis y memoria.

Redis se usa en Docker/Swarm (compartido entre réplicas). La versión en memoria
sirve para desarrollo sin Docker y para las pruebas automáticas.
"""

import json
import time
from collections.abc import Awaitable, Callable
from typing import Any, Protocol

from redis import asyncio as aioredis


class Cache(Protocol):
    async def get_json(self, key: str) -> Any | None: ...
    async def set_json(self, key: str, value: Any, ttl: int) -> None: ...
    async def delete(self, key: str) -> None: ...
    async def incr(self, key: str, ttl: int) -> int: ...
    async def ping(self) -> bool: ...
    async def close(self) -> None: ...


class MemoryCache:
    def __init__(self) -> None:
        self._data: dict[str, tuple[float, Any]] = {}

    def _alive(self, key: str) -> Any | None:
        item = self._data.get(key)
        if item is None:
            return None
        expires_at, value = item
        if expires_at < time.monotonic():
            self._data.pop(key, None)
            return None
        return value

    async def get_json(self, key: str) -> Any | None:
        return self._alive(key)

    async def set_json(self, key: str, value: Any, ttl: int) -> None:
        # Se serializa y deserializa para imitar a Redis (sin referencias compartidas).
        self._data[key] = (time.monotonic() + ttl, json.loads(json.dumps(value)))

    async def delete(self, key: str) -> None:
        self._data.pop(key, None)

    async def incr(self, key: str, ttl: int) -> int:
        current = self._alive(key)
        if current is None:
            self._data[key] = (time.monotonic() + ttl, 1)
            return 1
        expires_at, _ = self._data[key]
        self._data[key] = (expires_at, current + 1)
        return current + 1

    async def ping(self) -> bool:
        return True

    async def close(self) -> None:
        self._data.clear()


class RedisCache:
    def __init__(self, url: str) -> None:
        self._redis = aioredis.from_url(url, decode_responses=True)

    async def get_json(self, key: str) -> Any | None:
        raw = await self._redis.get(key)
        return None if raw is None else json.loads(raw)

    async def set_json(self, key: str, value: Any, ttl: int) -> None:
        await self._redis.set(key, json.dumps(value), ex=ttl)

    async def delete(self, key: str) -> None:
        await self._redis.delete(key)

    async def incr(self, key: str, ttl: int) -> int:
        async with self._redis.pipeline(transaction=True) as pipe:
            pipe.incr(key)
            pipe.expire(key, ttl, nx=True)
            value, _ = await pipe.execute()
        return int(value)

    async def ping(self) -> bool:
        try:
            return bool(await self._redis.ping())
        except Exception:
            return False

    async def close(self) -> None:
        await self._redis.aclose()


def build_cache(url: str) -> Cache:
    if url.startswith("memory://"):
        return MemoryCache()
    return RedisCache(url)


async def cached_with_backup(
    cache: Cache,
    key: str,
    ttl: int,
    backup_ttl: int,
    fetch: Callable[[], Awaitable[Any]],
) -> tuple[Any, bool, str]:
    """Devuelve (datos, stale, as_of).

    1. Si hay copia vigente en caché, la usa.
    2. Si no, consulta la fuente y guarda la copia vigente y un respaldo largo.
    3. Si la fuente falla y existe respaldo, lo devuelve marcado como stale.
    """
    fresh = await cache.get_json(f"{key}:fresh")
    if fresh is not None:
        return fresh["data"], False, fresh["as_of"]
    try:
        data = await fetch()
    except Exception:
        backup = await cache.get_json(f"{key}:backup")
        if backup is not None:
            return backup["data"], True, backup["as_of"]
        raise
    entry = {"data": data, "as_of": utc_now_iso()}
    await cache.set_json(f"{key}:fresh", entry, ttl)
    await cache.set_json(f"{key}:backup", entry, backup_ttl)
    return data, False, entry["as_of"]


def utc_now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
