# ═══════════════════════════════════════════════════════════════
# TradeSphere — кэш сигналов для экономии токенов
# Хранит последние анализы, чтобы не пересчитывать одно и то же
# ═══════════════════════════════════════════════════════════════

import json
import time
import hashlib
import os
from pathlib import Path

# Каталог данных (персистентность в Docker): переопределяется через env DATA_DIR
_DATA_DIR = Path(os.getenv("DATA_DIR", Path(__file__).parent.parent))
CACHE_DIR = _DATA_DIR / "cache"
CACHE_FILE = CACHE_DIR / "signals.json"
CACHE_TTL = 300  # 5 минут — данные считаются свежими

SIGNAL_HISTORY_FILE = CACHE_DIR / "signal_history.json"
MAX_HISTORY = 200  # максимум записей в истории


def _ensure_cache_dir():
    CACHE_DIR.mkdir(exist_ok=True)


def _load_cache() -> dict:
    _ensure_cache_dir()
    if CACHE_FILE.exists():
        try:
            return json.loads(CACHE_FILE.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def _save_cache(data: dict):
    _ensure_cache_dir()
    CACHE_FILE.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def _make_key(symbol: str, timeframe: str, indicators_hash: str) -> str:
    raw = f"{symbol}_{timeframe}_{indicators_hash}"
    return hashlib.md5(raw.encode()).hexdigest()


def _indicators_hash(indicators: dict) -> str:
    """Хэш ключевых значений индикаторов для определения «такой же рынок?»."""
    key_vals = [
        round(indicators.get("rsi", 0), 1),
        round(indicators.get("macd_hist", 0), 2),
        indicators.get("ema_trend", ""),
        indicators.get("adx", 0),
        indicators.get("bb_position", 0),
        indicators.get("stoch_k", 0),
        indicators.get("supertrend", ""),
        indicators.get("cmf", 0),
        indicators.get("cci", 0),
    ]
    return hashlib.md5(str(key_vals).encode()).hexdigest()[:12]


def get_cached_analysis(symbol: str, timeframe: str, indicators: dict) -> dict | None:
    """Получить кэшированный анализ, если он ещё свежий."""
    cache = _load_cache()
    key = _make_key(symbol, timeframe, _indicators_hash(indicators))
    if key in cache:
        entry = cache[key]
        if time.time() - entry.get("timestamp", 0) < CACHE_TTL:
            return entry.get("result")
    return None


def save_analysis_cache(symbol: str, timeframe: str, indicators: dict, result: dict):
    """Сохранить результат анализа в кэш."""
    cache = _load_cache()
    key = _make_key(symbol, timeframe, _indicators_hash(indicators))

    # Чистим старые записи
    now = time.time()
    cache = {k: v for k, v in cache.items() if now - v.get("timestamp", 0) < CACHE_TTL * 6}

    cache[key] = {
        "symbol": symbol,
        "timeframe": timeframe,
        "timestamp": now,
        "result": result,
    }
    _save_cache(cache)


def save_signal_history(signal: dict):
    """Сохранить отправленный сигнал в историю."""
    _ensure_cache_dir()
    history = []
    if SIGNAL_HISTORY_FILE.exists():
        try:
            history = json.loads(SIGNAL_HISTORY_FILE.read_text(encoding="utf-8"))
        except Exception:
            history = []

    signal["sent_at"] = time.time()
    signal["sent_at_str"] = time.strftime("%Y-%m-%d %H:%M:%S")
    history.insert(0, signal)

    if len(history) > MAX_HISTORY:
        history = history[:MAX_HISTORY]

    SIGNAL_HISTORY_FILE.write_text(json.dumps(history, ensure_ascii=False, indent=2), encoding="utf-8")


def get_signal_history(limit: int = 20) -> list:
    """Получить историю отправленных сигналов."""
    if not SIGNAL_HISTORY_FILE.exists():
        return []
    try:
        history = json.loads(SIGNAL_HISTORY_FILE.read_text(encoding="utf-8"))
        return history[:limit]
    except Exception:
        return []


def get_cache_stats() -> dict:
    """Статистика кэша."""
    cache = _load_cache()
    history = get_signal_history(1000)
    now = time.time()
    fresh = sum(1 for v in cache.values() if now - v.get("timestamp", 0) < CACHE_TTL)
    return {
        "cache_entries": len(cache),
        "fresh_entries": fresh,
        "total_signals": len(history),
        "signals_24h": sum(1 for s in history if now - s.get("sent_at", 0) < 86400),
    }
