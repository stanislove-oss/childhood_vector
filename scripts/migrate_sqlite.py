"""Однократный перенос старой базы в пустую PostgreSQL без изменения источника."""

import argparse
import sqlite3
from contextlib import closing
from pathlib import Path

from psycopg import sql

from app import db

TABLES = ("waitlist", "users", "family_accounts", "family_auth_windows", "family_sessions", "events")


def migrate(source: Path):
    counts = {}
    with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as old, db.conn() as dest:
        old.execute("BEGIN")
        found = {row[0] for row in old.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {"users", "waitlist", "events"} <= found:
            raise ValueError("Файл не похож на базу Вектора детства")
        targets = TABLES + ("dashboards", "activities")
        dest.execute(
            sql.SQL("LOCK TABLE {} IN ACCESS EXCLUSIVE MODE").format(
                sql.SQL(",").join(map(sql.Identifier, targets))
            )
        )
        for name in targets:
            table = sql.Identifier(name)
            if dest.execute(sql.SQL("SELECT 1 FROM {} LIMIT 1").format(table)).fetchone():
                raise ValueError("Целевая база должна быть пустой")
            if name not in found or name not in TABLES:
                continue
            rows = old.execute(f'SELECT * FROM "{name}"')
            fields = sql.SQL(",").join(sql.Identifier(col[0]) for col in rows.description)
            with dest.cursor().copy(sql.SQL("COPY {} ({}) FROM STDIN").format(table, fields)) as copy:
                for row in rows:
                    copy.write_row(row)
            counts[name] = dest.execute(sql.SQL("SELECT count(*) FROM {}").format(table)).fetchone()["count"]
            if counts[name] != old.execute(f'SELECT count(*) FROM "{name}"').fetchone()[0]:
                raise ValueError(f"Число записей не совпало в {name}")
        for name in ("events", "waitlist"):
            table = sql.Identifier(name)
            next_id = dest.execute(
                sql.SQL("SELECT COALESCE(MAX(id),0)+1 AS n FROM {}").format(table)
            ).fetchone()["n"]
            dest.execute(
                sql.SQL("ALTER TABLE {} ALTER COLUMN id RESTART WITH {}").format(table, sql.Literal(next_id))
            )
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    args = parser.parse_args()
    db.init()
    try:
        print(migrate(args.source))
    finally:
        db.close()
