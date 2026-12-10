# ═══════════════════════════════════════════════════════════════
# TradeSphere — платежи веб-аккаунтов и атомарная выдача подписки.
# ═══════════════════════════════════════════════════════════════

from __future__ import annotations

import hashlib
import secrets
import threading
import time

from database import DB_PATH
from db_compat import IS_POSTGRES, connect as db_connect
from payments import PaymentError
from subscriptions import PLANS

_LOCK = threading.RLock()
_schema_ready = False
ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def _connect():
    return db_connect(DB_PATH)


def _now() -> int:
    return int(time.time())


def init_payments_db() -> None:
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
                CREATE TABLE IF NOT EXISTS web_payments (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    provider TEXT NOT NULL,
                    external_id TEXT NOT NULL,
                    user_id INTEGER NOT NULL,
                    plan TEXT NOT NULL,
                    amount REAL NOT NULL,
                    currency TEXT NOT NULL DEFAULT 'RUB',
                    status TEXT NOT NULL DEFAULT 'pending',
                    created_at INTEGER NOT NULL,
                    paid_at INTEGER,
                    raw TEXT,
                    issued_key TEXT,
                    UNIQUE(provider, external_id)
                )
                """
            )
            if not IS_POSTGRES:
                try:
                    cols = {
                        row["name"]
                        for row in conn.execute(
                            "PRAGMA table_info(web_payments)"
                        ).fetchall()
                    }
                    if "issued_key" not in cols:
                        conn.execute(
                            "ALTER TABLE web_payments "
                            "ADD COLUMN issued_key TEXT"
                        )
                except Exception:
                    pass
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_web_payments_user "
                "ON web_payments(user_id)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_web_payments_status "
                "ON web_payments(status)"
            )
            conn.commit()
        finally:
            conn.close()
        _schema_ready = True


def _new_key() -> str:
    groups = [
        "".join(secrets.choice(ALPHABET) for _ in range(4))
        for _ in range(4)
    ]
    return "TS-" + "-".join(groups)


def _hash_key(key: str) -> str:
    value = (key or "").strip().upper()
    if value and not value.startswith("TS-"):
        value = "TS-" + value
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def create_payment_record(
    provider: str,
    external_id: str,
    user_id: int,
    plan: str,
    amount: float,
    currency: str = "RUB",
    raw: str = "",
) -> int:
    init_payments_db()
    conn = _connect()
    try:
        cur = conn.execute(
            "INSERT INTO web_payments "
            "(provider, external_id, user_id, plan, amount, currency, "
            "status, created_at, raw) "
            "VALUES (?, ?, ?, ?, ?, ?, 'pending', ?, ?) RETURNING id",
            (
                provider,
                external_id,
                int(user_id),
                plan,
                float(amount),
                currency or "RUB",
                _now(),
                (raw or "")[:8000],
            ),
        )
        row = cur.fetchone()
        conn.commit()
        if row is None:
            raise PaymentError("Не удалось сохранить платёж")
        return int(row["id"])
    except PaymentError:
        conn.rollback()
        raise
    except Exception as exc:
        conn.rollback()
        if "UNIQUE" in str(exc).upper() or "DUPLICATE" in str(exc).upper():
            raise PaymentError("Платёж уже существует")
        raise
    finally:
        conn.close()


def get_payment(provider: str, external_id: str) -> dict | None:
    init_payments_db()
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT * FROM web_payments "
            "WHERE provider = ? AND external_id = ?",
            (provider, str(external_id)),
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def fulfill_payment(
    provider: str, external_id: str, amount_paid: float | None = None
) -> dict:
    """Атомарно помечает платёж оплаченным и выдаёт/продлевает подписку."""
    init_payments_db()
    with _LOCK:
        conn = _connect()
        try:
            lock_sql = " FOR UPDATE" if IS_POSTGRES else ""
            row = conn.execute(
                "SELECT * FROM web_payments "
                "WHERE provider = ? AND external_id = ?" + lock_sql,
                (provider, str(external_id)),
            ).fetchone()
            if row is None:
                raise PaymentError("Платёж не найден")
            payment = dict(row)
            if payment.get("status") == "paid":
                return {
                    "ok": True,
                    "already_paid": True,
                    "user_id": int(payment["user_id"]),
                    "plan": payment["plan"],
                }
            if amount_paid is not None:
                expected = float(payment.get("amount") or 0)
                actual = float(amount_paid)
                if abs(actual - expected) > 0.01:
                    raise PaymentError(
                        f"Сумма платежа не совпадает: {actual} != {expected}"
                    )
            plan = str(payment.get("plan") or "")
            plan_data = PLANS.get(plan)
            if not plan_data:
                raise PaymentError("Неизвестный тариф в платеже")
            user_id = int(payment["user_id"])

            user = conn.execute(
                "SELECT email FROM web_users WHERE id = ?", (user_id,)
            ).fetchone()
            email = (user["email"] if user else "") or ""

            current = conn.execute(
                "SELECT s.expires_at, s.revoked FROM user_subscriptions us "
                "JOIN web_subscriptions s ON s.id = us.subscription_id "
                "WHERE us.user_id = ?",
                (user_id,),
            ).fetchone()
            now = _now()
            base = now
            if current is not None and not int(current["revoked"] or 0):
                base = max(base, int(current["expires_at"] or 0))
            days = int(plan_data["days"])
            expires_at = base + days * 86400

            key = _new_key()
            cur = conn.execute(
                "INSERT INTO web_subscriptions "
                "(email, key_hash, plan, created_at, expires_at, note) "
                "VALUES (?, ?, ?, ?, ?, ?) RETURNING id",
                (
                    email,
                    _hash_key(key),
                    plan,
                    now,
                    expires_at,
                    f"payment {provider} {external_id}",
                ),
            )
            sub_row = cur.fetchone()
            if sub_row is None:
                raise PaymentError("Не удалось создать подписку")
            sub_id = int(sub_row["id"])

            conn.execute(
                "DELETE FROM user_subscriptions WHERE user_id = ?",
                (user_id,),
            )
            conn.execute(
                "INSERT INTO user_subscriptions "
                "(user_id, subscription_id, linked_at) VALUES (?, ?, ?)",
                (user_id, sub_id, now),
            )
            conn.execute(
                "UPDATE web_payments SET status = 'paid', paid_at = ?, "
                "issued_key = ? WHERE id = ?",
                (now, key, int(payment["id"])),
            )
            conn.commit()
            return {
                "ok": True,
                "already_paid": False,
                "user_id": user_id,
                "plan": plan,
                "expires_at": expires_at,
                "subscription_id": sub_id,
            }
        except PaymentError:
            conn.rollback()
            raise
        except Exception as exc:
            conn.rollback()
            if "UNIQUE" in str(exc).upper() or "DUPLICATE" in str(exc).upper():
                raise PaymentError("Платёж уже обработан")
            raise
        finally:
            conn.close()


def claim_issued_key(user_id: int) -> dict | None:
    """Возвращает ключ последнего оплаченного платежа один раз."""
    init_payments_db()
    with _LOCK:
        conn = _connect()
        try:
            lock_sql = " FOR UPDATE" if IS_POSTGRES else ""
            row = conn.execute(
                "SELECT * FROM web_payments "
                "WHERE user_id = ? AND status = 'paid' "
                "AND issued_key IS NOT NULL "
                "ORDER BY paid_at DESC, id DESC LIMIT 1" + lock_sql,
                (int(user_id),),
            ).fetchone()
            if row is None:
                return None
            payment = dict(row)
            key = payment.get("issued_key")
            conn.execute(
                "UPDATE web_payments SET issued_key = NULL WHERE id = ?",
                (int(payment["id"]),),
            )
            conn.commit()
            return {
                "key": key,
                "plan": payment["plan"],
                "provider": payment["provider"],
                "paid_at": payment.get("paid_at"),
            }
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()


def list_payments(limit: int = 200) -> list[dict]:
    init_payments_db()
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT * FROM web_payments ORDER BY id DESC LIMIT ?",
            (int(limit),),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()
