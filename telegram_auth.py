# ═══════════════════════════════════════════════════════════════
# TradeSphere — доступ только через Telegram Mini App
#
# Проверяет подпись initData от Telegram, хранит пользователей
# и отдаёт username бота для страницы-заглушки.
# ═══════════════════════════════════════════════════════════════

from __future__ import annotations

import hashlib
import hmac
import json
import os
import threading
import time
from urllib.parse import parse_qsl

from database import DB_PATH
from db_compat import (
    IS_POSTGRES,
    connect as db_connect,
    table_columns,
)

MAX_AGE = int(os.getenv("TELEGRAM_AUTH_MAX_AGE", "86400"))
_DB_LOCK = threading.RLock()
_schema_ready = False
_bot_username: str | None = None
_bot_username_ts = 0.0


def _connect():
    return db_connect(DB_PATH)


def init_auth_db() -> None:
    global _schema_ready
    with _DB_LOCK:
        conn = _connect()
        try:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS telegram_users (
                    user_id INTEGER PRIMARY KEY,
                    username TEXT,
                    first_name TEXT,
                    last_name TEXT,
                    language_code TEXT,
                    is_premium INTEGER NOT NULL DEFAULT 0,
                    created_at INTEGER NOT NULL,
                    last_seen_at INTEGER NOT NULL,
                    risk_accepted INTEGER NOT NULL DEFAULT 0,
                    risk_accepted_at INTEGER,
                    plan TEXT NOT NULL DEFAULT 'free',
                    plan_expires_at INTEGER,
                    market_digest INTEGER NOT NULL DEFAULT 0
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS referrals (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    referrer_id INTEGER NOT NULL,
                    referred_id INTEGER NOT NULL UNIQUE,
                    created_at INTEGER NOT NULL,
                    paid_at INTEGER,
                    bonus_amount REAL NOT NULL DEFAULT 0
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS payments (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    provider TEXT NOT NULL,
                    payment_id TEXT NOT NULL,
                    plan TEXT NOT NULL,
                    amount REAL NOT NULL DEFAULT 0,
                    currency TEXT NOT NULL DEFAULT 'RUB',
                    status TEXT NOT NULL DEFAULT 'pending',
                    created_at INTEGER NOT NULL,
                    paid_at INTEGER,
                    payload TEXT,
                    UNIQUE(provider, payment_id)
                )
                """
            )
            if not IS_POSTGRES:
                columns = table_columns(conn, "telegram_users")
                if "risk_accepted" not in columns:
                    conn.execute(
                        "ALTER TABLE telegram_users "
                        "ADD COLUMN risk_accepted INTEGER NOT NULL DEFAULT 0"
                    )
                if "risk_accepted_at" not in columns:
                    conn.execute(
                        "ALTER TABLE telegram_users "
                        "ADD COLUMN risk_accepted_at INTEGER"
                    )
                if "plan" not in columns:
                    conn.execute(
                        "ALTER TABLE telegram_users "
                        "ADD COLUMN plan TEXT NOT NULL DEFAULT 'free'"
                    )
                if "plan_expires_at" not in columns:
                    conn.execute(
                        "ALTER TABLE telegram_users "
                        "ADD COLUMN plan_expires_at INTEGER"
                    )
                if "market_digest" not in columns:
                    conn.execute(
                        "ALTER TABLE telegram_users "
                        "ADD COLUMN market_digest INTEGER NOT NULL DEFAULT 0"
                    )
            conn.commit()
        finally:
            conn.close()
        _schema_ready = True


def _ensure_schema() -> None:
    if not _schema_ready:
        init_auth_db()


def _token() -> str:
    return os.getenv("TELEGRAM_BOT_TOKEN", "").strip()


def _data_check_string(pairs: dict[str, str], exclude_signature: bool) -> str:
    items = dict(pairs)
    if exclude_signature:
        items.pop("signature", None)
    return "\n".join(f"{key}={value}" for key, value in sorted(items.items()))


def validate_init_data(init_data: str) -> dict | None:
    """Проверяет подпись initData. Возвращает пользователя или None."""
    token = _token()
    if not token or not init_data:
        return None

    try:
        pairs = dict(parse_qsl(init_data, keep_blank_values=True))
    except ValueError:
        return None
    received_hash = pairs.pop("hash", "")
    if not received_hash:
        return None

    try:
        auth_date = int(pairs.get("auth_date", "0"))
    except ValueError:
        return None
    now = int(time.time())
    if auth_date <= 0 or now - auth_date > MAX_AGE or auth_date > now + 300:
        return None

    secret_key = hmac.new(
        b"WebAppData", token.encode("utf-8"), hashlib.sha256
    ).digest()
    valid = False
    # Новый Telegram добавляет signature; часть клиентов считает hash
    # как с ним, часть — без него. Проверяем оба варианта.
    for exclude_signature in (False, True):
        check_string = _data_check_string(pairs, exclude_signature)
        calculated = hmac.new(
            secret_key, check_string.encode("utf-8"), hashlib.sha256
        ).hexdigest()
        if hmac.compare_digest(calculated, received_hash):
            valid = True
            break
    if not valid:
        return None

    try:
        raw_user = json.loads(pairs.get("user", "{}"))
    except json.JSONDecodeError:
        return None
    try:
        user_id = int(raw_user.get("id"))
    except (TypeError, ValueError):
        return None

    return {
        "id": user_id,
        "username": raw_user.get("username") or "",
        "first_name": raw_user.get("first_name") or "",
        "last_name": raw_user.get("last_name") or "",
        "language_code": raw_user.get("language_code") or "",
        "is_premium": 1 if raw_user.get("is_premium") else 0,
    }


def build_init_data(user_id: int, username: str = "", first_name: str = "") -> str:
    """Внутренний initData для доверенных вызовов бота к локальному API."""
    token = _token()
    if not token:
        return ""
    from urllib.parse import urlencode

    params = {
        "auth_date": str(int(time.time())),
        "query_id": "AAH-internal",
        "user": json.dumps(
            {
                "id": int(user_id),
                "username": username or "",
                "first_name": first_name or "",
            },
            separators=(",", ":"),
        ),
    }
    check_string = "\n".join(f"{k}={v}" for k, v in sorted(params.items()))
    secret_key = hmac.new(
        b"WebAppData", token.encode("utf-8"), hashlib.sha256
    ).digest()
    params["hash"] = hmac.new(
        secret_key, check_string.encode("utf-8"), hashlib.sha256
    ).hexdigest()
    return urlencode(params)


def upsert_user(user: dict) -> None:
    """Сохраняет пользователя Telegram и обновляет last_seen."""
    _ensure_schema()
    now = int(time.time())
    with _DB_LOCK:
        conn = _connect()
        try:
            conn.execute(
                """
                INSERT INTO telegram_users
                    (user_id, username, first_name, last_name, language_code,
                     is_premium, created_at, last_seen_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    username = excluded.username,
                    first_name = excluded.first_name,
                    last_name = excluded.last_name,
                    language_code = excluded.language_code,
                    is_premium = excluded.is_premium,
                    last_seen_at = excluded.last_seen_at
                """,
                (
                    user["id"],
                    user.get("username", ""),
                    user.get("first_name", ""),
                    user.get("last_name", ""),
                    user.get("language_code", ""),
                    int(user.get("is_premium", 0)),
                    now,
                    now,
                ),
            )
            conn.commit()
        finally:
            conn.close()


def has_risk_acceptance(user_id: int) -> bool:
    _ensure_schema()
    with _DB_LOCK:
        conn = _connect()
        try:
            row = conn.execute(
                "SELECT risk_accepted FROM telegram_users WHERE user_id = ?",
                (int(user_id),),
            ).fetchone()
        finally:
            conn.close()
    return bool(row and row["risk_accepted"])


def accept_risk(user_id: int) -> None:
    _ensure_schema()
    now = int(time.time())
    with _DB_LOCK:
        conn = _connect()
        try:
            conn.execute(
                """
                INSERT INTO telegram_users
                    (user_id, username, first_name, last_name, language_code,
                     is_premium, created_at, last_seen_at, risk_accepted,
                     risk_accepted_at)
                VALUES (?, '', '', '', '', 0, ?, ?, 1, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    risk_accepted = 1,
                    risk_accepted_at = excluded.risk_accepted_at,
                    last_seen_at = excluded.last_seen_at
                """,
                (int(user_id), now, now, now),
            )
            conn.commit()
        finally:
            conn.close()


def _plan_override(user_id: int) -> str | None:
    raw = os.getenv("PREMIUM_USER_IDS", "")
    ids = {item.strip() for item in raw.split(",") if item.strip()}
    if str(int(user_id)) in ids:
        return "premium"
    return None


def get_user_plan(user_id: int) -> str:
    override = _plan_override(user_id)
    if override:
        return override
    _ensure_schema()
    with _DB_LOCK:
        conn = _connect()
        try:
            row = conn.execute(
                "SELECT plan, plan_expires_at FROM telegram_users "
                "WHERE user_id = ?",
                (int(user_id),),
            ).fetchone()
        finally:
            conn.close()
    plan = (row["plan"] if row else "free") or "free"
    if plan not in ("free", "pro", "premium"):
        return "free"
    expires = row["plan_expires_at"] if row else None
    if plan != "free" and expires and int(expires) < int(time.time()):
        return "free"
    return plan


def set_user_plan(user_id: int, plan: str, days: int = 30) -> None:
    plan = (plan or "free").lower()
    if plan not in ("free", "pro", "premium"):
        raise ValueError("Неизвестный тариф")
    accept_risk(user_id)
    _ensure_schema()
    expires = (
        int(time.time()) + max(1, days) * 86400 if plan != "free" else None
    )
    with _DB_LOCK:
        conn = _connect()
        try:
            conn.execute(
                "UPDATE telegram_users SET plan = ?, plan_expires_at = ? "
                "WHERE user_id = ?",
                (plan, expires, int(user_id)),
            )
            conn.commit()
        finally:
            conn.close()


def set_market_digest(user_id: int, enabled: bool) -> None:
    _ensure_schema()
    with _DB_LOCK:
        conn = _connect()
        try:
            conn.execute(
                "UPDATE telegram_users SET market_digest = ? WHERE user_id = ?",
                (1 if enabled else 0, int(user_id)),
            )
            conn.commit()
        finally:
            conn.close()


def get_market_digest_enabled(user_id: int) -> bool:
    _ensure_schema()
    with _DB_LOCK:
        conn = _connect()
        try:
            row = conn.execute(
                "SELECT market_digest FROM telegram_users WHERE user_id = ?",
                (int(user_id),),
            ).fetchone()
        finally:
            conn.close()
    return bool(row and row["market_digest"])


def list_market_digest_users() -> list[dict]:
    _ensure_schema()
    with _DB_LOCK:
        conn = _connect()
        try:
            rows = conn.execute(
                "SELECT user_id, username, first_name, plan "
                "FROM telegram_users WHERE market_digest = 1"
            ).fetchall()
        finally:
            conn.close()
    users = []
    for row in rows:
        item = dict(row)
        if get_user_plan(item["user_id"]) in ("pro", "premium"):
            users.append(item)
    return users


def get_bot_user(user_id: int) -> dict | None:
    _ensure_schema()
    with _DB_LOCK:
        conn = _connect()
        try:
            row = conn.execute(
                """
                SELECT user_id, username, first_name, last_name, created_at,
                       last_seen_at, risk_accepted, risk_accepted_at, plan,
                       plan_expires_at
                FROM telegram_users WHERE user_id = ?
                """,
                (int(user_id),),
            ).fetchone()
        finally:
            conn.close()
    return dict(row) if row else None


REFERRAL_RATE = 0.30


def register_referral(referrer_id: int, referred_id: int) -> bool:
    """Привязывает нового пользователя к пригласившему."""
    referrer_id = int(referrer_id)
    referred_id = int(referred_id)
    if referrer_id == referred_id:
        return False
    _ensure_schema()
    with _DB_LOCK:
        conn = _connect()
        try:
            exists = conn.execute(
                "SELECT 1 FROM telegram_users WHERE user_id = ?",
                (referrer_id,),
            ).fetchone()
            if not exists:
                return False
            conn.execute(
                """
                INSERT OR IGNORE INTO referrals
                    (referrer_id, referred_id, created_at)
                VALUES (?, ?, ?)
                """,
                (referrer_id, referred_id, int(time.time())),
            )
            conn.commit()
            return True
        finally:
            conn.close()


def get_referral_stats(user_id: int) -> dict:
    _ensure_schema()
    with _DB_LOCK:
        conn = _connect()
        try:
            row = conn.execute(
                """
                SELECT COUNT(*) AS invited,
                       COALESCE(SUM(CASE WHEN paid_at IS NOT NULL THEN 1 ELSE 0 END), 0) AS paid,
                       COALESCE(SUM(bonus_amount), 0) AS bonus
                FROM referrals WHERE referrer_id = ?
                """,
                (int(user_id),),
            ).fetchone()
        finally:
            conn.close()
    return {
        "invited": int(row["invited"]) if row else 0,
        "paid": int(row["paid"]) if row else 0,
        "bonus": float(row["bonus"]) if row else 0.0,
    }


def mark_referral_paid(referred_id: int, payment_amount: float,
                       rate: float = REFERRAL_RATE) -> float:
    """Начисляет бонус пригласившему после первого платежа реферала."""
    if payment_amount <= 0:
        return 0.0
    _ensure_schema()
    bonus = round(float(payment_amount) * rate, 2)
    with _DB_LOCK:
        conn = _connect()
        try:
            row = conn.execute(
                "SELECT id FROM referrals "
                "WHERE referred_id = ? AND paid_at IS NULL",
                (int(referred_id),),
            ).fetchone()
            if not row:
                return 0.0
            conn.execute(
                "UPDATE referrals SET paid_at = ?, bonus_amount = ? WHERE id = ?",
                (int(time.time()), bonus, row["id"]),
            )
            conn.commit()
        finally:
            conn.close()
    return bonus


async def get_bot_username() -> str:
    """Username бота для кнопки «Открыть в Telegram»."""
    global _bot_username, _bot_username_ts

    configured = os.getenv("TELEGRAM_BOT_USERNAME", "").strip().lstrip("@")
    if configured:
        return configured

    token = _token()
    if not token:
        return ""

    now = time.time()
    if _bot_username is not None:
        ttl = 3600 if _bot_username else 60
        if now - _bot_username_ts < ttl:
            return _bot_username

    try:
        from api.http_client import get_session

        session = get_session()
        async with session.get(
            f"https://api.telegram.org/bot{token}/getMe",
            timeout=3,
        ) as resp:
            data = await resp.json(content_type=None)
        username = (data.get("result") or {}).get("username") or ""
        _bot_username = username
        _bot_username_ts = now
        return username
    except Exception:
        # Не долбим Telegram на каждый запрос, если сеть недоступна.
        _bot_username = ""
        _bot_username_ts = now
        return ""


def is_configured() -> bool:
    return bool(_token())


def record_payment(
    user_id: int, provider: str, payment_id: str, plan: str,
    amount: float, currency: str = "RUB", payload: str = "",
) -> None:
    _ensure_schema()
    with _DB_LOCK:
        conn = _connect()
        try:
            conn.execute(
                """
                INSERT INTO payments
                    (user_id, provider, payment_id, plan, amount, currency,
                     status, created_at, payload)
                VALUES (?, ?, ?, ?, ?, ?, 'pending', ?, ?)
                ON CONFLICT(provider, payment_id) DO UPDATE SET
                    amount = excluded.amount,
                    plan = excluded.plan,
                    payload = excluded.payload
                """,
                (
                    int(user_id), provider, str(payment_id), plan,
                    float(amount), currency, int(time.time()), payload,
                ),
            )
            conn.commit()
        finally:
            conn.close()


def get_payment(provider: str, payment_id: str) -> dict | None:
    _ensure_schema()
    with _DB_LOCK:
        conn = _connect()
        try:
            row = conn.execute(
                "SELECT * FROM payments WHERE provider = ? AND payment_id = ?",
                (provider, str(payment_id)),
            ).fetchone()
        finally:
            conn.close()
    return dict(row) if row else None


def activate_payment(
    provider: str, payment_id: str, amount: float | None = None,
    bonus_base: float | None = None,
) -> dict | None:
    """Идемпотентно активирует оплаченный тариф и бонус рефереру."""
    payment = get_payment(provider, payment_id)
    if not payment:
        return None
    if payment.get("status") == "paid":
        return payment

    _ensure_schema()
    now = int(time.time())
    with _DB_LOCK:
        conn = _connect()
        try:
            conn.execute(
                "UPDATE payments SET status = 'paid', paid_at = ?, "
                "amount = COALESCE(?, amount) WHERE id = ?",
                (now, amount, payment["id"]),
            )
            conn.commit()
        finally:
            conn.close()

    set_user_plan(payment["user_id"], payment["plan"], days=30)
    mark_referral_paid(
        payment["user_id"],
        float(bonus_base if bonus_base is not None else (amount or payment["amount"])),
    )
    return get_payment(provider, payment_id)
