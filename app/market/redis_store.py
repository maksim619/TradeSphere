# ═══════════════════════════════════════════════════════════════
# Redis: распределённый rate-limit и кэш между инстансами.
# Без REDIS_URL используется SQLite/локальный кэш.
# ═══════════════════════════════════════════════════════════════

from __future__ import annotations

import json
import os
from typing import Any

REDIS_URL = os.getenv("REDIS_URL", "").strip()
_client = None


def get_client():
    global _client
    if not REDIS_URL:
        return None
    if _client is None:
        try:
            from redis import Redis
        except ImportError:
            return None
        _client = Redis.from_url(
            REDIS_URL,
            decode_responses=True,
            socket_connect_timeout=3,
            socket_timeout=3,
        )
    return _client


def rate_allow_redis(key: str, max_requests: int, window_seconds: int) -> bool:
    client = get_client()
    if client is None:
        raise RuntimeError("Redis is not configured")
    count = client.incr(f"rate:{key}")
    if count == 1:
        client.expire(f"rate:{key}", window_seconds)
    return int(count) <= max_requests


def cache_get(key: str) -> Any | None:
    client = get_client()
    if client is None:
        return None
    try:
        raw = client.get(f"cache:{key}")
    except Exception:
        return None
    if raw is None:
        return None
    try:
        return json.loads(raw)
    except ValueError:
        return None


def cache_set(key: str, value: Any, ttl: int) -> None:
    client = get_client()
    if client is None:
        return
    try:
        client.setex(f"cache:{key}", ttl, json.dumps(value, ensure_ascii=False))
    except Exception:
        pass
