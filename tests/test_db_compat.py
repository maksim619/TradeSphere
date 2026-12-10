import sqlite3

import db_compat


def test_sqlite_connect_and_columns(tmp_path):
    path = str(tmp_path / "test.db")
    conn = db_compat.connect(path)
    try:
        conn.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, name TEXT)")
        cols = db_compat.table_columns(conn, "t")
        assert "id" in cols and "name" in cols
    finally:
        conn.close()


def test_postgres_translation(monkeypatch):
    monkeypatch.setattr(db_compat, "IS_POSTGRES", True)
    sql = db_compat.translate_sql(
        "CREATE TABLE x (id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "added_at TEXT DEFAULT (datetime('now')))"
    )
    assert "BIGSERIAL PRIMARY KEY" in sql
    assert "CURRENT_TIMESTAMP" in sql
    assert "?" not in sql

    insert = db_compat.translate_sql(
        "INSERT OR IGNORE INTO referrals (a) VALUES (?)"
    )
    assert "INSERT INTO referrals" in insert
    assert "ON CONFLICT DO NOTHING" in insert
    assert "%s" in insert
