# ═══════════════════════════════════════════════════════════════
# TradeSphere — локальная БД SQLite (история + база знаний + FTS5)
# ═══════════════════════════════════════════════════════════════

import datetime
import os
import sys
import tempfile
import threading
from contextlib import contextmanager

from app.storage.db_compat import (
    IS_POSTGRES,
    connect as db_connect,
    table_columns,
)


def _default_data_dir() -> str:
    env_dir = os.getenv("DATA_DIR", "").strip()
    if env_dir:
        return env_dir
    if os.getenv("KIVY_BUILD", "").lower() == "ios" or sys.platform == "ios":
        return os.path.join(os.path.expanduser("~/Documents"), "TradeSphere")
    mobile_dir = (
        os.getenv("ANDROID_PRIVATE", "").strip()
        or os.getenv("ANDROID_APP_PATH", "").strip()
    )
    if mobile_dir:
        return mobile_dir
    if getattr(sys, "frozen", False):
        base = os.getenv("APPDATA") or os.path.expanduser("~")
        return os.path.join(base, "TradeSphere")
    # Корень проекта (app/storage/database.py → TradeSphere/)
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


# Каталог данных: для установленного exe — %APPDATA%\TradeSphere.
_DATA_DIR = _default_data_dir()
try:
    os.makedirs(_DATA_DIR, exist_ok=True)
except OSError:
    _DATA_DIR = os.path.join(tempfile.gettempdir(), "TradeSphere")
    os.makedirs(_DATA_DIR, exist_ok=True)
DB_PATH = os.path.join(_DATA_DIR, "tradesphere.db")
_FTS_REQUESTED = os.getenv("TRADESPHERE_DISABLE_FTS", "").strip().lower() not in (
    "1", "true", "yes", "on",
)
_FTS_AVAILABLE = False

MAX_KNOWLEDGE_CHUNKS = 200

# Глобальная сессия с потокобезопасностью
_conn = None
_conn_lock = threading.Lock()


def get_connection():
    """Возвращает общее (pool) соединение SQLite с поддержкой потоков.

    Одно соединение на процесс, check_same_thread=False,
    синхронизация через блокировку. Устраняет накладные расходы
    на открытие/закрытие при каждой операции.
    """
    global _conn
    with _conn_lock:
        if _conn is None:
            _conn = db_connect(DB_PATH)
        return _conn


@contextmanager
def _cursor():
    """Контекст-менеджер для безопасного доступа из разных потоков."""
    conn = get_connection()
    with _conn_lock:
        cur = conn.cursor()
        try:
            yield cur
            conn.commit()
        finally:
            cur.close()


def init_db() -> None:
    """Создаёт таблицы и (если поддерживается) FTS5 индекс, применяет миграции."""
    global _FTS_AVAILABLE
    conn = get_connection()
    with _conn_lock:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                type TEXT NOT NULL,
                query_text TEXT,
                response_json TEXT
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS knowledge_base (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source TEXT,
                title TEXT,
                chunk_index INTEGER,
                content TEXT,
                added_at TEXT DEFAULT (datetime('now'))
            )
        """)
        conn.commit()

        # FTS5 есть не во всех сборках SQLite (например, на Android).
        # Если модуль недоступен — работаем без него через подстрочный поиск.
        _FTS_AVAILABLE = False
        if not IS_POSTGRES and _FTS_REQUESTED:
            try:
                conn.execute("""
                    CREATE VIRTUAL TABLE IF NOT EXISTS knowledge_fts USING fts5(
                        content, tokenize='unicode61'
                    )
                """)
                conn.commit()
                _FTS_AVAILABLE = True
            except Exception:
                try:
                    conn.rollback()
                except Exception:
                    pass
                _FTS_AVAILABLE = False

        _migrate_add_title(conn)
        if not IS_POSTGRES and _FTS_AVAILABLE:
            _rebuild_fts(conn)
        _init_rate_limiter(conn)


def _migrate_add_title(conn) -> None:
    """Добавляет колонку title, если её нет (миграция со старой версии)."""
    if IS_POSTGRES:
        return
    try:
        cols = table_columns(conn, "knowledge_base")
        if "title" not in cols:
            conn.execute("ALTER TABLE knowledge_base ADD COLUMN title TEXT")
            conn.commit()
    except Exception:
        pass


def _rebuild_fts(conn) -> None:
    """Перестраивает FTS-индекс из содержимого knowledge_base."""
    if IS_POSTGRES or not _FTS_AVAILABLE:
        return
    try:
        conn.execute("DELETE FROM knowledge_fts")
        rows = conn.execute("SELECT id, content FROM knowledge_base").fetchall()
        for r in rows:
            if r["content"]:
                conn.execute(
                    "INSERT INTO knowledge_fts (rowid, content) VALUES (?, ?)",
                    (r["id"], r["content"]),
                )
        conn.commit()
    except Exception:
        pass


# ─── История запросов ────────────────────────────────────────

def save_to_history(type_: str, query_text: str, response_json: str) -> None:
    with _cursor() as cur:
        cur.execute(
            "INSERT INTO history (timestamp, type, query_text, response_json) VALUES (?, ?, ?, ?)",
            (datetime.datetime.now().isoformat(), type_, query_text, response_json),
        )


def get_history(limit: int = 100, offset: int = 0) -> list:
    conn = get_connection()
    with _conn_lock:
        rows = conn.execute(
            "SELECT * FROM history ORDER BY timestamp DESC LIMIT ? OFFSET ?",
            (limit, offset),
        ).fetchall()
    return [dict(r) for r in rows]


def count_history() -> int:
    conn = get_connection()
    with _conn_lock:
        n = conn.execute("SELECT COUNT(*) AS n FROM history").fetchone()["n"]
    return n


def clear_history() -> None:
    with _cursor() as cur:
        cur.execute("DELETE FROM history")


# ─── База знаний ─────────────────────────────────────────────

def add_knowledge_chunks(source: str, chunks: list, title: str = "") -> None:
    """Сохранить фрагменты текста в базу знаний + обновить FTS."""
    with _cursor() as cur:
        count = cur.execute("SELECT COUNT(*) AS n FROM knowledge_base").fetchone()["n"]
        if count + len(chunks) > MAX_KNOWLEDGE_CHUNKS:
            excess = count + len(chunks) - MAX_KNOWLEDGE_CHUNKS
            cur.execute(
                "DELETE FROM knowledge_base WHERE id IN (SELECT id FROM knowledge_base ORDER BY added_at ASC LIMIT ?)",
                (excess,),
            )
        for i, chunk in enumerate(chunks):
            cur.execute(
                "INSERT INTO knowledge_base (source, title, chunk_index, content) VALUES (?, ?, ?, ?)",
                (source, title or source, i, chunk),
            )
        if not IS_POSTGRES and _FTS_AVAILABLE:
            try:
                cur.execute("DELETE FROM knowledge_fts")
                rows = cur.execute("SELECT id, content FROM knowledge_base").fetchall()
                for r in rows:
                    if r["content"]:
                        cur.execute(
                            "INSERT INTO knowledge_fts (rowid, content) VALUES (?, ?)",
                            (r["id"], r["content"]),
                        )
            except Exception:
                pass


def get_all_knowledge() -> list:
    """Все записи, сгруппированные по source (последний фрагмент каждого источника)."""
    conn = get_connection()
    with _conn_lock:
        rows = conn.execute("""
            SELECT
                MIN(id) as id,
                source,
                MIN(title) as title,
                MIN(added_at) as added_at,
                MIN(content) as content,
                COUNT(*) as chunk_count
            FROM knowledge_base
            GROUP BY source
            ORDER BY MIN(added_at) DESC
        """).fetchall()
    return [dict(r) for r in rows]


def delete_knowledge(chunk_id: int) -> None:
    """Удаляет все фрагменты источника по минимальному id."""
    with _cursor() as cur:
        row = cur.execute("SELECT source FROM knowledge_base WHERE id = ?", (chunk_id,)).fetchone()
        if row:
            cur.execute("DELETE FROM knowledge_base WHERE source = ?", (row["source"],))
        if not IS_POSTGRES and _FTS_AVAILABLE:
            try:
                cur.execute("DELETE FROM knowledge_fts")
                rows = cur.execute("SELECT id, content FROM knowledge_base").fetchall()
                for r in rows:
                    if r["content"]:
                        cur.execute(
                            "INSERT INTO knowledge_fts (rowid, content) VALUES (?, ?)",
                            (r["id"], r["content"]),
                        )
            except Exception:
                pass


def clear_knowledge() -> None:
    with _cursor() as cur:
        cur.execute("DELETE FROM knowledge_base")
        if not IS_POSTGRES and _FTS_AVAILABLE:
            try:
                cur.execute("DELETE FROM knowledge_fts")
            except Exception:
                pass


def count_knowledge() -> int:
    conn = get_connection()
    with _conn_lock:
        n = conn.execute("SELECT COUNT(*) AS n FROM knowledge_base").fetchone()["n"]
    return n


def search_knowledge(query: str, top_n: int = 3) -> list:
    """Поиск по FTS5 с подстрочным fallback.

    Использует полнотекстовый индекс — быстрый поиск без
    загрузки всех записей в память.
    """
    if not query:
        return []

    conn = get_connection()
    if IS_POSTGRES:
        with _conn_lock:
            rows = conn.execute(
                "SELECT * FROM knowledge_base WHERE content ILIKE ? "
                "ORDER BY added_at DESC LIMIT ?",
                (f"%{query}%", top_n),
            ).fetchall()
        return [dict(r) for r in rows]

    rows = []
    if _FTS_AVAILABLE:
        with _conn_lock:
            try:
                # Заменяем запрос на FTS5-синтаксис (OR по словам)
                words = [w for w in query.split() if len(w) > 2]
                if not words:
                    return []
                fts_query = " OR ".join(f'"{w}"' for w in words)
                rows = conn.execute(
                    """SELECT k.* FROM knowledge_fts
                       JOIN knowledge_base k ON k.id = knowledge_fts.rowid
                       WHERE knowledge_fts MATCH ?
                       ORDER BY rank LIMIT ?""",
                    (fts_query, top_n),
                ).fetchall()
            except Exception:
                rows = []
    if rows:
        return [dict(r) for r in rows]

    # Fallback: подстрочный поиск по последним записям
    return _fallback_search(query, top_n)


def _fallback_search(query: str, top_n: int = 3) -> list:
    """Подстрочный поиск без FTS (страховка для не-ASCII запросов)."""
    words = [w.lower() for w in query.split() if len(w) >= 2]
    if not words:
        return []

    conn = get_connection()
    with _conn_lock:
        rows = conn.execute("SELECT * FROM knowledge_base").fetchall()

    scored = []
    for row in rows:
        content_lower = (row["content"] or "").lower()
        score = sum(1 for w in words if w in content_lower)
        if score > 0:
            scored.append((score, dict(row)))

    scored.sort(key=lambda x: x[0], reverse=True)
    return [item for _, item in scored[:top_n]]


def get_recent_knowledge(top_n: int = 3) -> list:
    """Последние добавленные фрагменты."""
    conn = get_connection()
    with _conn_lock:
        rows = conn.execute(
            "SELECT * FROM knowledge_base ORDER BY added_at DESC LIMIT ?", (top_n,)
        ).fetchall()
    return [dict(r) for r in rows]


# ─── Rate limiter storage ────────────────────────────────────

def _init_rate_limiter(conn) -> None:
    """Таблица для persistent rate limiter (вызывается при init_db)."""
    conn.execute("""
        CREATE TABLE IF NOT EXISTS rate_limits (
            key TEXT PRIMARY KEY,
            count INTEGER NOT NULL DEFAULT 0,
            window_start REAL NOT NULL
        )
    """)
    conn.commit()


def rate_allow(key: str, max_requests: int, window_seconds: int) -> bool:
    """Атомарно проверяет/инкрементирует лимит запросов.

    Возвращает True, если запрос разрешён. Persistent между рестартами.
    """
    try:
        from app.market.redis_store import REDIS_URL, rate_allow_redis

        if REDIS_URL:
            return rate_allow_redis(key, max_requests, window_seconds)
    except Exception:
        pass

    conn = get_connection()
    with _conn_lock:
        now = __import__("time").time()
        row = conn.execute(
            "SELECT count, window_start FROM rate_limits WHERE key = ?", (key,)
        ).fetchone()
        if row is None:
            conn.execute(
                "INSERT INTO rate_limits (key, count, window_start) VALUES (?, 1, ?)",
                (key, now),
            )
            conn.commit()
            return True
        count, window_start = row["count"], row["window_start"]
        if now - window_start >= window_seconds:
            conn.execute(
                "UPDATE rate_limits SET count = 1, window_start = ? WHERE key = ?",
                (now, key),
            )
            conn.commit()
            return True
        if count >= max_requests:
            return False
        conn.execute(
            "UPDATE rate_limits SET count = count + 1 WHERE key = ?", (key,)
        )
        conn.commit()
        return True

