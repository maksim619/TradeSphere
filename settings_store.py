# ═══════════════════════════════════════════════════════════════
# TradeSphere — настройки приложения
#
# Здесь хранится только выбор бирж. API-ключи и модели задаются
# в .env: основной мозг — DeepSeek, для скриншотов — vision-модель.
# ═══════════════════════════════════════════════════════════════

from __future__ import annotations

import os
import threading
import time

from database import DB_PATH
from db_compat import connect as db_connect

AVAILABLE_EXCHANGES = (
    "binance",
    "bybit",
    "okx",
    "bitget",
    "kucoin",
    "gate",
    "htx",
)
DEFAULT_EXCHANGES = list(AVAILABLE_EXCHANGES)

# Ключи старой версии с настройками API. Они больше не используются:
# ключи задаются в .env, поэтому удаляем их из SQLite.
_OLD_SECRET_KEYS = (
    "ai_provider", "ai_base_url", "ai_api_key", "ai_model", "ai_vision_model",
    "scanner_provider", "scanner_base_url", "scanner_api_key", "scanner_model",
    "newsapi_key", "telegram_bot_token", "telegram_chat_id", "app_url",
    "outbound_proxy_url",
)

_DB_LOCK = threading.RLock()
_schema_ready = False
_cache: dict = {"ts": 0.0, "value": None}


def _connect():
    return db_connect(DB_PATH)


def init_settings_db() -> None:
    """Создаёт таблицу настроек (совместима со старой схемой)."""
    global _schema_ready
    with _DB_LOCK:
        conn = _connect()
        try:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS app_settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    is_secret INTEGER NOT NULL DEFAULT 0,
                    updated_at TEXT NOT NULL
                )
                """
            )
            placeholders = ",".join("?" for _ in _OLD_SECRET_KEYS)
            conn.execute(
                f"DELETE FROM app_settings WHERE key IN ({placeholders})",
                _OLD_SECRET_KEYS,
            )
            conn.execute("DROP TABLE IF EXISTS admin_auth")
            conn.commit()
        finally:
            conn.close()
        _schema_ready = True
        _invalidate_cache()


def _ensure_schema() -> None:
    if not _schema_ready:
        init_settings_db()


def _invalidate_cache() -> None:
    _cache["ts"] = 0.0
    _cache["value"] = None


def _reset_for_tests() -> None:
    global _schema_ready
    _schema_ready = False
    _invalidate_cache()


def get_setting(key: str, default=None):
    _ensure_schema()
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT value FROM app_settings WHERE key = ?", (key,)
        ).fetchone()
    finally:
        conn.close()
    if not row or row["value"] in (None, ""):
        return default
    return row["value"]


def set_setting(key: str, value: str) -> None:
    _ensure_schema()
    with _DB_LOCK:
        conn = _connect()
        try:
            if value in (None, ""):
                conn.execute("DELETE FROM app_settings WHERE key = ?", (key,))
            else:
                conn.execute(
                    """
                    INSERT INTO app_settings (key, value, is_secret, updated_at)
                    VALUES (?, ?, 0, ?)
                    ON CONFLICT(key) DO UPDATE SET
                        value = excluded.value,
                        is_secret = 0,
                        updated_at = excluded.updated_at
                    """,
                    (key, value, time.strftime("%Y-%m-%d %H:%M:%S")),
                )
            conn.commit()
        finally:
            conn.close()
    _invalidate_cache()


def _env_exchanges() -> list[str]:
    raw = os.getenv("ENABLED_EXCHANGES", "")
    if not raw.strip():
        return []
    return [item.strip().lower() for item in raw.split(",") if item.strip()]


def get_enabled_exchanges() -> list[str]:
    """Биржи, выбранные пользователем. По умолчанию — все доступные."""
    cached = _cache["value"]
    if cached is not None and time.time() - _cache["ts"] < 1.0:
        return list(cached)

    raw = get_setting("enabled_exchanges", "")
    items = [item.strip().lower() for item in (raw or "").split(",") if item.strip()]
    if not items:
        items = _env_exchanges()
    if not items:
        items = DEFAULT_EXCHANGES

    enabled = [ex for ex in AVAILABLE_EXCHANGES if ex in set(items)]
    if not enabled:
        enabled = DEFAULT_EXCHANGES
    _cache["ts"] = time.time()
    _cache["value"] = list(enabled)
    return list(enabled)


def set_enabled_exchanges(values: list[str]) -> list[str]:
    """Сохраняет выбор бирж. Хотя бы одна биржа обязательна."""
    if not isinstance(values, list):
        raise ValueError("Список бирж должен быть массивом")
    requested = {str(item).strip().lower() for item in values if str(item).strip()}
    unknown = requested - set(AVAILABLE_EXCHANGES)
    if unknown:
        raise ValueError("Неизвестные биржи: " + ", ".join(sorted(unknown)))
    enabled = [ex for ex in AVAILABLE_EXCHANGES if ex in requested]
    if not enabled:
        raise ValueError("Выберите хотя бы одну биржу")
    set_setting("enabled_exchanges", ",".join(enabled))
    return enabled


def exchange_state(labels: dict) -> dict:
    """Состояние для UI: все доступные биржи с отметкой выбранных."""
    enabled = set(get_enabled_exchanges())
    return {
        "exchanges": [
            {
                "id": ex,
                "label": labels.get(ex, ex),
                "enabled": ex in enabled,
            }
            for ex in AVAILABLE_EXCHANGES
        ],
        "enabled": get_enabled_exchanges(),
    }
