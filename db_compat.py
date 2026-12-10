# ═══════════════════════════════════════════════════════════════
# Совместимость SQLite / PostgreSQL.
#
# Без DATABASE_URL приложение работает на SQLite как раньше.
# С DATABASE_URL=postgresql://... все запросы идут в PostgreSQL.
# ═══════════════════════════════════════════════════════════════

from __future__ import annotations

import os
import re
import sqlite3
import threading
from typing import Any

DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
IS_POSTGRES = DATABASE_URL.startswith(("postgres://", "postgresql://"))

_pool = None
_pool_lock = threading.Lock()


def _pg_pool():
    global _pool
    if _pool is None:
        with _pool_lock:
            if _pool is None:
                from psycopg_pool import ConnectionPool
                from psycopg.rows import dict_row

                _pool = ConnectionPool(
                    DATABASE_URL,
                    min_size=1,
                    max_size=int(os.getenv("DB_POOL_SIZE", "20")),
                    kwargs={"row_factory": dict_row},
                    open=True,
                )
    return _pool


class PGCursor:
    def __init__(self, cursor):
        self._cursor = cursor

    def execute(self, sql: str, params=()):
        self._cursor.execute(translate_sql(sql), params)
        return self

    def fetchone(self):
        return self._cursor.fetchone()

    def fetchall(self):
        return self._cursor.fetchall()

    def close(self):
        self._cursor.close()

    def __iter__(self):
        return iter(self._cursor)


class PGConnection:
    def __init__(self):
        self._conn = _pg_pool().getconn()
        self._returned = False

    def execute(self, sql: str, params=()):
        pragma = _pragma(sql)
        if pragma is not None:
            return pragma
        return self._conn.execute(translate_sql(sql), params)

    def cursor(self):
        return PGCursor(self._conn.cursor())

    def commit(self):
        self._conn.commit()

    def rollback(self):
        self._conn.rollback()

    def close(self):
        if not self._returned:
            self._returned = True
            self._conn.rollback()
            _pg_pool().putconn(self._conn)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        if exc_type:
            self.rollback()
        self.close()


class _Rows:
    def __init__(self, rows):
        self._rows = rows

    def fetchall(self):
        return self._rows

    def fetchone(self):
        return self._rows[0] if self._rows else None


def _pragma(sql: str):
    match = re.match(r"\s*PRAGMA\s+table_info\((\w+)\)", sql, re.I)
    if not match:
        if re.match(r"\s*PRAGMA\b", sql, re.I):
            return _Rows([])
        return None
    table = match.group(1)
    conn = _pg_pool().getconn()
    try:
        rows = conn.execute(
            "SELECT column_name AS name FROM information_schema.columns "
            "WHERE table_name = %s",
            (table,),
        ).fetchall()
    finally:
        _pg_pool().putconn(conn)
    return _Rows(rows)


def translate_sql(sql: str) -> str:
    if not IS_POSTGRES:
        return sql
    text = sql
    text = re.sub(
        r"INTEGER\s+PRIMARY\s+KEY\s+AUTOINCREMENT",
        "BIGSERIAL PRIMARY KEY",
        text,
        flags=re.I,
    )
    text = re.sub(r"datetime\('now'\)", "CURRENT_TIMESTAMP", text, flags=re.I)
    text = re.sub(
        r"DEFAULT\s+\(CURRENT_TIMESTAMP\)",
        "DEFAULT (CURRENT_TIMESTAMP::text)",
        text,
        flags=re.I,
    )
    text = re.sub(r"\bINSERT\s+OR\s+IGNORE\s+INTO\b", "INSERT INTO", text, flags=re.I)
    if re.search(r"\bINSERT\s+INTO\s+referrals\b", text, re.I) and \
            "ON CONFLICT" not in text.upper():
        text = text.rstrip().rstrip(";") + " ON CONFLICT DO NOTHING"
    text = text.replace("?", "%s")
    return text


def connect(sqlite_path: str):
    if IS_POSTGRES:
        return PGConnection()
    conn = sqlite3.connect(sqlite_path, timeout=5, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=5000")
    return conn


def table_columns(conn, table: str) -> set[str]:
    try:
        rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
        return {row["name"] for row in rows}
    except Exception:
        return set()
