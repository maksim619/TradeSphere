# ═══════════════════════════════════════════════════════════════
# TradeSphere — веб-аккаунты
#
# Регистрация по email, PBKDF2-пароли, серверные сессии в БД.
# ═══════════════════════════════════════════════════════════════

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re
import secrets
import threading
import time

from database import DB_PATH
from db_compat import connect as db_connect

SESSION_COOKIE = "ts_session"
SESSION_HEADER = "x-session-token"
SESSION_DAYS = int(os.getenv("SESSION_DAYS", "30"))
PASSWORD_ITERATIONS = 390000
MAX_PASSWORD_LENGTH = 200

_LOCK = threading.RLock()
_schema_ready = False
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _connect():
    return db_connect(DB_PATH)


def _now() -> int:
    return int(time.time())


def init_accounts_db() -> None:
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
                CREATE TABLE IF NOT EXISTS web_users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    email TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL,
                    name TEXT,
                    created_at INTEGER NOT NULL,
                    last_login_at INTEGER
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS web_sessions (
                    token_hash TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    created_at INTEGER NOT NULL,
                    expires_at INTEGER NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_web_sessions_user "
                "ON web_sessions(user_id)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_web_sessions_expires "
                "ON web_sessions(expires_at)"
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS web_oauth_identities (
                    provider TEXT NOT NULL,
                    subject TEXT NOT NULL,
                    user_id INTEGER NOT NULL,
                    email TEXT,
                    created_at INTEGER NOT NULL,
                    PRIMARY KEY (provider, subject)
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_web_oauth_user "
                "ON web_oauth_identities(user_id)"
            )
            conn.commit()
        finally:
            conn.close()
        _schema_ready = True


def normalize_email(email: str) -> str:
    return (email or "").strip().lower()


def valid_email(email: str) -> bool:
    return bool(_EMAIL_RE.match(email or ""))


def _hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, PASSWORD_ITERATIONS
    )
    return "pbkdf2_sha256${}${}${}".format(
        PASSWORD_ITERATIONS,
        base64.b64encode(salt).decode("ascii"),
        base64.b64encode(digest).decode("ascii"),
    )


def _verify_password(password: str, stored: str) -> bool:
    try:
        algo, iterations, salt_b64, hash_b64 = (stored or "").split("$", 3)
        if algo != "pbkdf2_sha256":
            return False
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(hash_b64)
        actual = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), salt, int(iterations)
        )
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def _row_to_user(row) -> dict | None:
    if row is None:
        return None
    data = dict(row)
    return {
        "id": int(data["id"]),
        "email": data.get("email") or "",
        "name": data.get("name") or "",
        "created_at": int(data.get("created_at") or 0),
        "last_login_at": data.get("last_login_at"),
    }


def user_payload(user: dict | None) -> dict | None:
    if not user:
        return None
    return {
        "id": user["id"],
        "email": user["email"],
        "name": user.get("name") or "",
        "created_at": user.get("created_at"),
        "last_login_at": user.get("last_login_at"),
    }


def get_user(user_id: int) -> dict | None:
    init_accounts_db()
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT * FROM web_users WHERE id = ?", (int(user_id),)
        ).fetchone()
        return _row_to_user(row)
    finally:
        conn.close()


def get_user_by_email(email: str) -> dict | None:
    init_accounts_db()
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT * FROM web_users WHERE email = ?",
            (normalize_email(email),),
        ).fetchone()
        return _row_to_user(row)
    finally:
        conn.close()


def create_user(email: str, password: str, name: str = "") -> dict:
    init_accounts_db()
    email = normalize_email(email)
    if not valid_email(email):
        raise ValueError("Укажите корректный email")
    if not password or len(password) < 8:
        raise ValueError("Пароль должен быть не короче 8 символов")
    if len(password) > MAX_PASSWORD_LENGTH:
        raise ValueError("Пароль слишком длинный")
    name = (name or "").strip()[:80]
    if get_user_by_email(email) is not None:
        raise ValueError("Этот email уже зарегистрирован")

    conn = _connect()
    try:
        cur = conn.execute(
            "INSERT INTO web_users "
            "(email, password_hash, name, created_at, last_login_at) "
            "VALUES (?, ?, ?, ?, ?) RETURNING id",
            (email, _hash_password(password), name, _now(), _now()),
        )
        row = cur.fetchone()
        conn.commit()
        if row is None:
            raise RuntimeError("Не удалось создать аккаунт")
        user_id = int(row["id"])
    except Exception as exc:
        conn.rollback()
        if "UNIQUE" in str(exc).upper() or "DUPLICATE" in str(exc).upper():
            raise ValueError("Этот email уже зарегистрирован")
        raise
    finally:
        conn.close()
    return get_user(user_id)


def authenticate(email: str, password: str) -> dict | None:
    init_accounts_db()
    email = normalize_email(email)
    if not email or not password:
        return None
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT * FROM web_users WHERE email = ?", (email,)
        ).fetchone()
        if row is None:
            return None
        stored = row["password_hash"]
    finally:
        conn.close()
    if not _verify_password(password, stored):
        return None
    user = _row_to_user(row)
    if user is None:
        return None
    conn = _connect()
    try:
        conn.execute(
            "UPDATE web_users SET last_login_at = ? WHERE id = ?",
            (_now(), user["id"]),
        )
        conn.commit()
    finally:
        conn.close()
    user["last_login_at"] = _now()
    return user


def _hash_token(token: str) -> str:
    return hashlib.sha256((token or "").encode("utf-8")).hexdigest()


def create_session(user_id: int, days: int | None = None) -> str:
    init_accounts_db()
    duration = int(days if days is not None else SESSION_DAYS)
    duration = max(1, min(duration, 365))
    token = secrets.token_urlsafe(32)
    now = _now()
    conn = _connect()
    try:
        conn.execute(
            "DELETE FROM web_sessions WHERE expires_at <= ?", (now,)
        )
        conn.execute(
            "INSERT INTO web_sessions "
            "(token_hash, user_id, created_at, expires_at) "
            "VALUES (?, ?, ?, ?)",
            (_hash_token(token), int(user_id), now, now + duration * 86400),
        )
        conn.commit()
    finally:
        conn.close()
    return token


def get_user_by_session(token: str) -> dict | None:
    if not token:
        return None
    init_accounts_db()
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT u.* FROM web_sessions s "
            "JOIN web_users u ON u.id = s.user_id "
            "WHERE s.token_hash = ? AND s.expires_at > ?",
            (_hash_token(token), _now()),
        ).fetchone()
        return _row_to_user(row)
    finally:
        conn.close()


def delete_session(token: str) -> None:
    if not token:
        return
    init_accounts_db()
    conn = _connect()
    try:
        conn.execute(
            "DELETE FROM web_sessions WHERE token_hash = ?",
            (_hash_token(token),),
        )
        conn.commit()
    finally:
        conn.close()


def get_user_by_oauth(provider: str, subject: str) -> dict | None:
    init_accounts_db()
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT user_id FROM web_oauth_identities "
            "WHERE provider = ? AND subject = ?",
            (provider, subject),
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        return None
    return get_user(int(row["user_id"]))


def link_oauth_identity(
    provider: str, subject: str, user_id: int, email: str = ""
) -> dict:
    """Привязывает внешний аккаунт к пользователю, не перепривязывая чужие."""
    init_accounts_db()
    existing = get_user_by_oauth(provider, subject)
    if existing is not None:
        return existing
    conn = _connect()
    try:
        conn.execute(
            "INSERT INTO web_oauth_identities "
            "(provider, subject, user_id, email, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (provider, subject, int(user_id), email or "", _now()),
        )
        conn.commit()
    except Exception as exc:
        conn.rollback()
        if "UNIQUE" not in str(exc).upper() and "DUPLICATE" not in str(exc).upper():
            raise
        existing = get_user_by_oauth(provider, subject)
        if existing is not None:
            return existing
        raise
    finally:
        conn.close()
    user = get_user(int(user_id))
    if user is None:
        raise RuntimeError("Пользователь для OAuth не найден")
    return user


def find_or_create_oauth_user(
    provider: str,
    subject: str,
    email: str,
    name: str,
    email_verified: bool = True,
) -> dict:
    """Возвращает аккаунт для OAuth-входа, создавая его при необходимости."""
    init_accounts_db()
    existing = get_user_by_oauth(provider, subject)
    if existing is not None:
        return existing

    email = normalize_email(email)
    if email and email_verified and valid_email(email):
        user = get_user_by_email(email)
        if user is None:
            try:
                user = create_user(email, secrets.token_urlsafe(32), name)
            except ValueError:
                user = get_user_by_email(email)
        if user is not None:
            return link_oauth_identity(provider, subject, user["id"], email)

    synthetic = "{}@oauth.local".format(
        "{}.{}".format(
            provider,
            hashlib.sha256(subject.encode("utf-8")).hexdigest()[:16],
        )
    )
    user = get_user_by_email(synthetic)
    if user is None:
        user = create_user(synthetic, secrets.token_urlsafe(32), name)
    return link_oauth_identity(provider, subject, user["id"], email or synthetic)


def count_users() -> int:
    init_accounts_db()
    conn = _connect()
    try:
        row = conn.execute("SELECT COUNT(*) AS n FROM web_users").fetchone()
        return int(row["n"]) if row else 0
    finally:
        conn.close()
