"""Перенос данных SQLite → PostgreSQL.

Использование:
    python tools/migrate_sqlite_to_pg.py \
        --sqlite data/tradesphere.db \
        --database-url postgresql://tradesphere:pass@host:5432/tradesphere

Скрипт создаёт таблицы через приложение и копирует данные.
FTS-индекс не переносится: в PostgreSQL поиск идёт через ILIKE.
Файл .settings.key нужно отдельно положить в общий DATA_DIR.
"""

from __future__ import annotations

import argparse
import os
import sqlite3
import sys

TABLES = (
    "history",
    "knowledge_base",
    "app_settings",
    "telegram_users",
    "referrals",
)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sqlite", default="data/tradesphere.db")
    parser.add_argument("--database-url", required=True)
    args = parser.parse_args()

    if not os.path.exists(args.sqlite):
        raise SystemExit(f"SQLite не найден: {args.sqlite}")

    os.environ["DATABASE_URL"] = args.database_url
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

    import psycopg
    from psycopg.rows import dict_row

    import database
    import settings_store
    import telegram_auth

    database.init_db()
    settings_store.init_settings_db()
    telegram_auth.init_auth_db()

    src = sqlite3.connect(args.sqlite)
    src.row_factory = sqlite3.Row
    dst = psycopg.connect(args.database_url, row_factory=dict_row)

    try:
        for table in TABLES:
            exists = src.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                (table,),
            ).fetchone()
            if not exists:
                print(f"skip {table}: нет в SQLite")
                continue

            src_cols = [
                row["name"]
                for row in src.execute(f"PRAGMA table_info({table})").fetchall()
            ]
            dst_cols = {
                row["column_name"]
                for row in dst.execute(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_name = %s",
                    (table,),
                ).fetchall()
            }
            cols = [col for col in src_cols if col in dst_cols]
            if not cols:
                print(f"skip {table}: нет общих колонок")
                continue

            rows = src.execute(f"SELECT {', '.join(cols)} FROM {table}").fetchall()
            placeholders = ", ".join(["%s"] * len(cols))
            sql = (
                f"INSERT INTO {table} ({', '.join(cols)}) "
                f"VALUES ({placeholders}) ON CONFLICT DO NOTHING"
            )
            for row in rows:
                dst.execute(sql, tuple(row[col] for col in cols))
            dst.commit()
            print(f"copied {table}: {len(rows)}")

        for table in ("history", "knowledge_base", "referrals"):
            exists = src.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                (table,),
            ).fetchone()
            if not exists:
                continue
            seq = dst.execute(
                "SELECT pg_get_serial_sequence(%s, 'id') AS seq", (table,)
            ).fetchone()["seq"]
            if seq:
                dst.execute(
                    f"SELECT setval(%s, COALESCE(MAX(id), 1), MAX(id) IS NOT NULL) "
                    f"FROM {table}",
                    (seq,),
                )
        dst.commit()
    finally:
        src.close()
        dst.close()

    print("Миграция завершена. Скопируйте .settings.key в общий DATA_DIR.")


if __name__ == "__main__":
    main()
