# ═══════════════════════════════════════════════════════════════
# TradeSphere — веб-подписки
#
# Ключ доступа → cookie → проверка срока и плана.
# Данные хранятся в tradesphere.db (SQLite) или PostgreSQL.
# ═══════════════════════════════════════════════════════════════

from __future__ import annotations

import datetime
import hashlib
import math
import re
import secrets
import threading
import time

from database import DB_PATH
from db_compat import connect as db_connect

COOKIE_NAME = "ts_sub"
KEY_HEADER = "x-subscription-key"
MAX_DAYS = 3650
_LOCK = threading.RLock()
_schema_ready = False

PLANS: dict[str, dict] = {
    "free": {
        "id": "free",
        "name": "FREE",
        "price": 0,
        "currency": "RUB",
        "period": "всегда",
        "days": 0,
        "daily_ai": 5,
        "features": [
            "Просмотр сайта и описание функций",
            "Один бесплатный анализ графика в день",
            "Базовые торговые сигналы",
        ],
    },
    "pro": {
        "id": "pro",
        "name": "PRO",
        "price": 990,
        "currency": "RUB",
        "period": "месяц",
        "days": 30,
        "daily_ai": 30,
        "features": [
            "Анализ графиков и скриншотов без лимитов",
            "Торговые сигналы с стоп-лоссом и тейк-профитами",
            "Сравнение цен на 7 биржах (спот + перпетуал)",
            "AI-консультант и калькулятор позиции",
            "30 AI-запросов в день",
            "Оплата: ЮKassa, СБП, Robokassa, CloudPayments, Payeer, FreeKassa",
        ],
    },
    "premium": {
        "id": "premium",
        "name": "PREMIUM",
        "price": 2490,
        "currency": "RUB",
        "period": "месяц",
        "days": 30,
        "daily_ai": 100,
        "features": [
            "Всё из тарифа PRO",
            "База знаний и рыночный дайджест",
            "Прогноз активов на неделю, месяц и год",
            "100 AI-запросов в день",
            "Приоритетная очередь AI",
            "Оплата: ЮKassa, СБП, Robokassa, CloudPayments, Payeer, FreeKassa",
        ],
    },
}

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_KEY_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def _connect():
    return db_connect(DB_PATH)


def _now() -> int:
    return int(time.time())


def _today() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")


def init_subscriptions_db() -> None:
    global _schema_ready
    if _schema_ready:
        return
    with _LOCK:
        if _schema_ready:
            return
        conn = _connect()
        try:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS web_subscriptions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    email TEXT,
                    key_hash TEXT NOT NULL UNIQUE,
                    plan TEXT NOT NULL,
                    created_at INTEGER NOT NULL,
                    expires_at INTEGER NOT NULL,
                    last_seen_at INTEGER,
                    revoked INTEGER NOT NULL DEFAULT 0,
                    note TEXT
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS subscription_requests (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    email TEXT NOT NULL,
                    plan TEXT NOT NULL,
                    note TEXT,
                    status TEXT NOT NULL DEFAULT 'new',
                    created_at INTEGER NOT NULL,
                    issued_key TEXT
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS subscription_usage (
                    subscription_id INTEGER NOT NULL,
                    day TEXT NOT NULL,
                    count INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY (subscription_id, day)
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_web_sub_key "
                "ON web_subscriptions(key_hash)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_web_sub_expires "
                "ON web_subscriptions(expires_at)"
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS user_subscriptions (
                    user_id INTEGER PRIMARY KEY,
                    subscription_id INTEGER NOT NULL UNIQUE,
                    linked_at INTEGER NOT NULL
                )
                """
            )
            conn.commit()
        finally:
            conn.close()
        _schema_ready = True


def normalize_key(raw: str) -> str:
    value = (raw or "").strip().upper().replace(" ", "").replace("—", "-")
    if value and not value.startswith("TS-"):
        value = "TS-" + value
    return value


def _hash_key(raw: str) -> str:
    return hashlib.sha256(normalize_key(raw).encode("utf-8")).hexdigest()


def _new_key() -> str:
    groups = [
        "".join(secrets.choice(_KEY_ALPHABET) for _ in range(4))
        for _ in range(4)
    ]
    return "TS-" + "-".join(groups)


def _plan(plan: str) -> dict:
    key = (plan or "").strip().lower()
    if key not in PLANS:
        raise ValueError("Неизвестный тариф")
    return PLANS[key]


def _row_to_sub(row) -> dict | None:
    if row is None:
        return None
    data = dict(row)
    plan = PLANS.get(str(data.get("plan", "")).lower())
    if not plan:
        return None
    expires_at = int(data.get("expires_at") or 0)
    seconds_left = max(0, expires_at - _now())
    return {
        "id": int(data["id"]),
        "email": data.get("email") or "",
        "plan": plan["id"],
        "plan_name": plan["name"],
        "price": plan["price"],
        "currency": plan["currency"],
        "created_at": int(data.get("created_at") or 0),
        "expires_at": expires_at,
        "expires_at_iso": datetime.datetime.fromtimestamp(
            expires_at, datetime.timezone.utc
        ).isoformat(),
        "last_seen_at": data.get("last_seen_at"),
        "revoked": bool(data.get("revoked")),
        "days_left": int(math.ceil(seconds_left / 86400)),
        "daily_ai": plan["daily_ai"],
        "active": not bool(data.get("revoked")) and seconds_left > 0,
    }


def get_subscription_by_key(raw: str) -> dict | None:
    key = normalize_key(raw)
    if len(key) < 10:
        return None
    init_subscriptions_db()
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT * FROM web_subscriptions WHERE key_hash = ?",
            (_hash_key(key),),
        ).fetchone()
        return _row_to_sub(row)
    finally:
        conn.close()


def get_subscription_for_user(user_id: int) -> dict | None:
    init_subscriptions_db()
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT s.* FROM user_subscriptions us "
            "JOIN web_subscriptions s ON s.id = us.subscription_id "
            "WHERE us.user_id = ?",
            (int(user_id),),
        ).fetchone()
        return _row_to_sub(row)
    finally:
        conn.close()


def link_subscription(user_id: int, sub_id: int) -> dict:
    """Привязывает ключ к аккаунту. Один ключ — один аккаунт."""
    init_subscriptions_db()
    conn = _connect()
    try:
        existing = conn.execute(
            "SELECT user_id FROM user_subscriptions WHERE subscription_id = ?",
            (int(sub_id),),
        ).fetchone()
        if existing is not None and int(existing["user_id"]) != int(user_id):
            raise ValueError("Этот ключ уже привязан к другому аккаунту")
        conn.execute(
            "DELETE FROM user_subscriptions WHERE user_id = ?",
            (int(user_id),),
        )
        conn.execute(
            "INSERT INTO user_subscriptions "
            "(user_id, subscription_id, linked_at) VALUES (?, ?, ?)",
            (int(user_id), int(sub_id), _now()),
        )
        conn.commit()
    except ValueError:
        conn.rollback()
        raise
    except Exception as exc:
        conn.rollback()
        if "UNIQUE" in str(exc).upper() or "DUPLICATE" in str(exc).upper():
            raise ValueError("Этот ключ уже привязан к другому аккаунту")
        raise
    finally:
        conn.close()
    sub = get_subscription(sub_id)
    if sub is None:
        raise ValueError("Подписка не найдена")
    return sub


def get_subscription(sub_id: int) -> dict | None:
    init_subscriptions_db()
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT * FROM web_subscriptions WHERE id = ?", (int(sub_id),)
        ).fetchone()
        return _row_to_sub(row)
    finally:
        conn.close()


def activate_subscription(raw: str) -> dict | None:
    sub = get_subscription_by_key(raw)
    if not sub or not sub["active"]:
        return None
    conn = _connect()
    try:
        conn.execute(
            "UPDATE web_subscriptions SET last_seen_at = ? WHERE id = ?",
            (_now(), sub["id"]),
        )
        conn.commit()
    finally:
        conn.close()
    return sub


def create_subscription(
    email: str,
    plan: str,
    days: int | None = None,
    note: str = "",
) -> tuple[str, dict]:
    init_subscriptions_db()
    plan_data = _plan(plan)
    email = (email or "").strip()
    if email and not _EMAIL_RE.match(email):
        raise ValueError("Некорректный email")
    try:
        duration = int(days) if days is not None else int(plan_data["days"])
    except (TypeError, ValueError):
        raise ValueError("Некорректный срок подписки")
    if duration < 1 or duration > MAX_DAYS:
        raise ValueError(f"Срок должен быть от 1 до {MAX_DAYS} дней")

    now = _now()
    expires_at = now + duration * 86400
    for _ in range(8):
        key = _new_key()
        conn = _connect()
        try:
            conn.execute(
                "INSERT INTO web_subscriptions "
                "(email, key_hash, plan, created_at, expires_at, note) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    email,
                    _hash_key(key),
                    plan_data["id"],
                    now,
                    expires_at,
                    (note or "")[:500],
                ),
            )
            conn.commit()
        except Exception as exc:
            conn.rollback()
            if "UNIQUE" in str(exc).upper() or "DUPLICATE" in str(exc).upper():
                continue
            raise
        finally:
            conn.close()
        sub = get_subscription_by_key(key)
        if sub is None:
            continue
        return key, sub
    raise RuntimeError("Не удалось создать уникальный ключ")


def create_request(email: str, plan: str, note: str = "") -> int:
    init_subscriptions_db()
    plan_data = _plan(plan)
    email = (email or "").strip().lower()
    if not _EMAIL_RE.match(email):
        raise ValueError("Укажите корректный email")
    conn = _connect()
    try:
        cur = conn.execute(
            "INSERT INTO subscription_requests "
            "(email, plan, note, status, created_at) "
            "VALUES (?, ?, ?, 'new', ?) RETURNING id",
            (email, plan_data["id"], (note or "")[:1000], _now()),
        )
        row = cur.fetchone()
        conn.commit()
        if row is None:
            raise RuntimeError("Не удалось сохранить заявку")
        return int(row["id"])
    finally:
        conn.close()


def list_requests(limit: int = 100, status: str | None = None) -> list[dict]:
    init_subscriptions_db()
    conn = _connect()
    try:
        if status:
            rows = conn.execute(
                "SELECT * FROM subscription_requests WHERE status = ? "
                "ORDER BY id DESC LIMIT ?",
                (status, int(limit)),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM subscription_requests ORDER BY id DESC LIMIT ?",
                (int(limit),),
            ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def issue_request(request_id: int, days: int | None = None) -> tuple[str, dict]:
    init_subscriptions_db()
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT * FROM subscription_requests WHERE id = ?",
            (int(request_id),),
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        raise ValueError("Заявка не найдена")
    data = dict(row)
    if data.get("status") == "issued":
        raise ValueError("По этой заявке ключ уже выдан")
    key, sub = create_subscription(
        data["email"], data["plan"], days=days, note=f"request #{request_id}"
    )
    conn = _connect()
    try:
        conn.execute(
            "UPDATE subscription_requests SET status = 'issued' WHERE id = ?",
            (int(request_id),),
        )
        conn.commit()
    finally:
        conn.close()
    return key, sub


def list_subscriptions(limit: int = 200) -> list[dict]:
    init_subscriptions_db()
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT * FROM web_subscriptions ORDER BY id DESC LIMIT ?",
            (int(limit),),
        ).fetchall()
        result = []
        for row in rows:
            sub = _row_to_sub(row)
            if sub:
                result.append(sub)
        return result
    finally:
        conn.close()


def revoke_subscription(sub_id: int) -> bool:
    init_subscriptions_db()
    conn = _connect()
    try:
        cur = conn.execute(
            "UPDATE web_subscriptions SET revoked = 1 WHERE id = ?",
            (int(sub_id),),
        )
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def extend_subscription(sub_id: int, days: int) -> dict | None:
    init_subscriptions_db()
    try:
        duration = int(days)
    except (TypeError, ValueError):
        raise ValueError("Некорректный срок")
    if duration < 1 or duration > MAX_DAYS:
        raise ValueError(f"Срок должен быть от 1 до {MAX_DAYS} дней")
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT * FROM web_subscriptions WHERE id = ?", (int(sub_id),)
        ).fetchone()
        if row is None:
            return None
        base = max(_now(), int(row["expires_at"] or 0))
        conn.execute(
            "UPDATE web_subscriptions SET expires_at = ?, revoked = 0 WHERE id = ?",
            (base + duration * 86400, int(sub_id)),
        )
        conn.commit()
    finally:
        conn.close()
    return get_subscription(sub_id)


def consume_ai_usage(sub_id: int, plan: str) -> tuple[bool, int, int]:
    plan_data = PLANS.get((plan or "").lower())
    limit = int(plan_data["daily_ai"]) if plan_data else 0
    if limit <= 0:
        return True, 0, 0
    init_subscriptions_db()
    day = _today()
    with _LOCK:
        conn = _connect()
        try:
            row = conn.execute(
                "SELECT count FROM subscription_usage "
                "WHERE subscription_id = ? AND day = ?",
                (int(sub_id), day),
            ).fetchone()
            used = int(row["count"]) if row else 0
            if used >= limit:
                return False, used, limit
            conn.execute(
                "INSERT INTO subscription_usage (subscription_id, day, count) "
                "VALUES (?, ?, 1) "
                "ON CONFLICT(subscription_id, day) "
                "DO UPDATE SET count = subscription_usage.count + 1",
                (int(sub_id), day),
            )
            conn.commit()
            return True, used + 1, limit
        finally:
            conn.close()


def usage_status(sub_id: int, plan: str) -> dict:
    plan_data = PLANS.get((plan or "").lower())
    limit = int(plan_data["daily_ai"]) if plan_data else 0
    init_subscriptions_db()
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT count FROM subscription_usage "
            "WHERE subscription_id = ? AND day = ?",
            (int(sub_id), _today()),
        ).fetchone()
        used = int(row["count"]) if row else 0
    finally:
        conn.close()
    return {
        "used": used,
        "limit": limit,
        "remaining": max(0, limit - used) if limit else None,
    }


def plans_payload() -> list[dict]:
    return [
        {
            **plan,
            "price_label": f"{plan['price']:,} ₽".replace(",", " "),
        }
        for plan in PLANS.values()
    ]


def subscription_payload(sub: dict) -> dict:
    data = dict(sub)
    data.update(usage_status(sub["id"], sub["plan"]))
    data["active"] = bool(sub.get("active"))
    return data
