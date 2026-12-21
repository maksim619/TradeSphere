# ═══════════════════════════════════════════════════════════════
# Ограничитель одновременных запросов к AI.
# С REDIS_URL лимит общий для всех инстансов приложения.
# Без Redis — локальный asyncio.Semaphore.
# ═══════════════════════════════════════════════════════════════

from __future__ import annotations

import asyncio
import os
from contextlib import asynccontextmanager

MAX_CONCURRENCY = max(1, int(os.getenv("AI_MAX_CONCURRENCY", "8")))
QUEUE_TIMEOUT = max(1.0, float(os.getenv("AI_QUEUE_TIMEOUT", "30")))
REDIS_URL = os.getenv("REDIS_URL", "").strip()

_semaphore = asyncio.Semaphore(MAX_CONCURRENCY)
_redis = None


def _redis_client():
    global _redis
    if not REDIS_URL:
        return None
    if _redis is None:
        try:
            from redis.asyncio import Redis
        except ImportError:
            return None
        _redis = Redis.from_url(
            REDIS_URL,
            decode_responses=True,
            socket_connect_timeout=3,
            socket_timeout=3,
        )
    return _redis


async def _acquire_shared() -> bool | None:
    client = _redis_client()
    if client is None:
        return None
    try:
        count = int(await client.incr("ai:inflight"))
        if count == 1:
            await client.expire("ai:inflight", 300)
        if count <= MAX_CONCURRENCY:
            return True
        await client.decr("ai:inflight")
        return False
    except Exception:
        return None


async def _release_shared() -> None:
    client = _redis_client()
    if client is not None:
        try:
            await client.decr("ai:inflight")
        except Exception:
            pass


@asynccontextmanager
async def ai_slot():
    if REDIS_URL:
        deadline = asyncio.get_running_loop().time() + QUEUE_TIMEOUT
        while True:
            acquired = await _acquire_shared()
            if acquired is None:
                break
            if acquired:
                try:
                    yield
                finally:
                    await _release_shared()
                return
            if asyncio.get_running_loop().time() >= deadline:
                raise ConnectionError(
                    "Очередь AI перегружена. Попробуйте через несколько секунд."
                )
            await asyncio.sleep(0.5)

    try:
        await asyncio.wait_for(_semaphore.acquire(), timeout=QUEUE_TIMEOUT)
    except asyncio.TimeoutError as exc:
        raise ConnectionError(
            "Очередь AI перегружена. Попробуйте через несколько секунд."
        ) from exc
    try:
        yield
    finally:
        _semaphore.release()
