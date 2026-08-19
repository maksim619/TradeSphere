# ═══════════════════════════════════════════════════════════════
# TradeSphere — кэширование рыночных данных
# Снижает нагрузку на внешние API (yfinance, CoinGecko)
# ═══════════════════════════════════════════════════════════════

import time
import threading
from typing import Callable, Optional

_cache: dict = {}
_lock = threading.Lock()

DEFAULT_TTL = 60  # секунд


def get_cached(key: str) -> Optional[str]:
    """Возвращает кэшированное значение, если оно ещё свежее."""
    with _lock:
        entry = _cache.get(key)
        if entry and time.time() - entry["ts"] < entry["ttl"]:
            return entry["value"]
    return None


def set_cached(key: str, value: str, ttl: int = DEFAULT_TTL) -> None:
    """Сохраняет значение в кэш с TTL."""
    with _lock:
        _cache[key] = {"value": value, "ts": time.time(), "ttl": ttl}
        # Очистка устаревших записей (не чаще каждого вызова)
        now = time.time()
        expired = [k for k, v in _cache.items() if now - v["ts"] >= v["ttl"]]
        for k in expired:
            _cache.pop(k, None)


async def get_cached_market_data(key: str, fetcher: Callable, ttl: int = DEFAULT_TTL) -> str:
    """Возвращает данные из кэша, либо вызывает fetcher и кэширует результат."""
    cached = get_cached(key)
    if cached is not None:
        return cached
    try:
        value = await fetcher()
    except Exception:
        return ""
    if value:
        set_cached(key, value, ttl)
    return value


def clear_cache() -> None:
    """Полная очистка кэша."""
    with _lock:
        _cache.clear()
