# ═══════════════════════════════════════════════════════════════
# Простой TTL-кэш ответов AI.
# Повторный запрос с теми же данными возвращается мгновенно.
# ═══════════════════════════════════════════════════════════════

from __future__ import annotations

import threading
import time

from app.market.redis_store import cache_get, cache_set


class TTLCache:
    def __init__(self, ttl: int, maxsize: int = 128):
        self.ttl = ttl
        self.maxsize = maxsize
        self._data: dict[str, tuple[float, object]] = {}
        self._lock = threading.Lock()

    def get(self, key: str):
        shared = cache_get(key)
        if shared is not None:
            return shared
        now = time.time()
        with self._lock:
            item = self._data.get(key)
            if not item:
                return None
            expires, value = item
            if expires <= now:
                self._data.pop(key, None)
                return None
            return value

    def set(self, key: str, value) -> None:
        cache_set(key, value, self.ttl)
        with self._lock:
            if len(self._data) >= self.maxsize:
                # Удаляем самый старый элемент.
                oldest = min(self._data, key=lambda k: self._data[k][0])
                self._data.pop(oldest, None)
            self._data[key] = (time.time() + self.ttl, value)

    def clear(self) -> None:
        with self._lock:
            self._data.clear()
