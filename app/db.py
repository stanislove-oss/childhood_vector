"""Хранилище на SQLite: без отдельного сервера БД, файл создаётся автоматически.

Таблицы:
  waitlist — заявки с лендинга (email + ответы микро-опроса)
  users    — анонимные пользователи беты, накопленный профиль и сохранённый («замороженный») план
  events   — всё, что делает пользователь: выбор цепочки, выполненные шаги, ответы, feedback
"""
from __future__ import annotations

import json
import os
import sqlite3
import time
from contextlib import contextmanager

DB_PATH = os.getenv("DB_PATH", "vector.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS waitlist (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  email TEXT NOT NULL UNIQUE,
  child_age TEXT, district TEXT, pain TEXT, source TEXT,
  utm TEXT, created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS users (
  id TEXT PRIMARY KEY,
  profile TEXT NOT NULL,
  answered TEXT NOT NULL DEFAULT '[]',
  chain_id TEXT,
  plan TEXT,
  visits INTEGER NOT NULL DEFAULT 1,
  created_at REAL NOT NULL, last_seen REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS family_accounts (
  id TEXT PRIMARY KEY, email TEXT NOT NULL UNIQUE, salt BLOB NOT NULL, verifier BLOB NOT NULL,
  guide_uid TEXT UNIQUE, plan TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS family_auth_windows (
  source TEXT PRIMARY KEY, window INTEGER NOT NULL, attempts INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS family_sessions (
  digest TEXT PRIMARY KEY, owner TEXT NOT NULL REFERENCES family_accounts(id), expires REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id TEXT, type TEXT NOT NULL, payload TEXT, created_at REAL NOT NULL
);
"""


@contextmanager
def conn():
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    try:
        yield c
        c.commit()
    finally:
        c.close()


def init():
    with conn() as c:
        c.executescript(SCHEMA)
        # миграция для баз, созданных до появления «замороженного» плана
        cols = {r["name"] for r in c.execute("PRAGMA table_info(users)")}
        if "plan" not in cols:
            c.execute("ALTER TABLE users ADD COLUMN plan TEXT")


def log(user_id: str | None, type_: str, payload: dict | None = None):
    with conn() as c:
        insert_event(c, user_id, type_, payload)


def insert_event(c, user_id: str | None, type_: str, payload: dict | None):
    c.execute("INSERT INTO events(user_id,type,payload,created_at) VALUES (?,?,?,?)",
              (user_id, type_, json.dumps(payload or {}, ensure_ascii=False), time.time()))
