from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterable

from .config import settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS books (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    author TEXT DEFAULT '',
    genre TEXT DEFAULT '网文',
    created_at TEXT DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS chapters (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    book_id INTEGER NOT NULL,
    idx INTEGER NOT NULL,
    title TEXT NOT NULL,
    raw_text TEXT NOT NULL,
    clean_text TEXT NOT NULL,
    summary TEXT DEFAULT '',
    word_count INTEGER DEFAULT 0,
    UNIQUE(book_id, idx)
);

CREATE TABLE IF NOT EXISTS entities (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    book_id INTEGER NOT NULL,
    type TEXT NOT NULL,
    name TEXT NOT NULL,
    aliases TEXT DEFAULT '[]',
    description TEXT DEFAULT '',
    first_chapter INTEGER DEFAULT 1,
    attributes TEXT DEFAULT '{}',
    UNIQUE(book_id, type, name)
);

CREATE TABLE IF NOT EXISTS relations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    book_id INTEGER NOT NULL,
    src_id INTEGER NOT NULL,
    dst_id INTEGER NOT NULL,
    type TEXT NOT NULL,
    since_chapter INTEGER DEFAULT 1,
    evidence_chapter INTEGER DEFAULT 1,
    confidence REAL DEFAULT 0.8
);

CREATE TABLE IF NOT EXISTS states (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    book_id INTEGER NOT NULL,
    entity_id INTEGER NOT NULL,
    chapter_idx INTEGER NOT NULL,
    realm TEXT DEFAULT '',
    location TEXT DEFAULT '',
    alive INTEGER DEFAULT 1,
    note TEXT DEFAULT '',
    UNIQUE(entity_id, chapter_idx)
);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    book_id INTEGER NOT NULL,
    chapter_idx INTEGER NOT NULL,
    type TEXT DEFAULT 'chapter',
    participants TEXT DEFAULT '[]',
    location TEXT DEFAULT '',
    description TEXT DEFAULT '',
    thread_id INTEGER
);

CREATE TABLE IF NOT EXISTS threads (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    book_id INTEGER NOT NULL,
    type TEXT DEFAULT 'foreshadow',
    title TEXT NOT NULL,
    setup_chapter INTEGER NOT NULL,
    status TEXT DEFAULT 'open',
    planned_payoff INTEGER,
    actual_payoff INTEGER,
    related TEXT DEFAULT '[]',
    note TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS outlines (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    book_id INTEGER NOT NULL,
    level TEXT DEFAULT 'chapter',
    parent_id INTEGER,
    idx INTEGER DEFAULT 1,
    title TEXT DEFAULT '',
    goal TEXT DEFAULT '',
    conflict TEXT DEFAULT '',
    turn TEXT DEFAULT '',
    hook TEXT DEFAULT '',
    status TEXT DEFAULT 'planned'
);

CREATE TABLE IF NOT EXISTS chunks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    book_id INTEGER NOT NULL,
    chapter_idx INTEGER NOT NULL,
    scene_idx INTEGER DEFAULT 0,
    text TEXT NOT NULL,
    tokens TEXT DEFAULT '',
    embedding TEXT DEFAULT '[]',
    meta TEXT DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS issues (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    book_id INTEGER NOT NULL,
    chapter_idx INTEGER,
    type TEXT NOT NULL,
    severity TEXT DEFAULT 'P1',
    description TEXT NOT NULL,
    evidence TEXT DEFAULT '',
    suggestion TEXT DEFAULT '',
    status TEXT DEFAULT 'open',
    created_at TEXT DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS drafts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    book_id INTEGER NOT NULL,
    chapter_idx INTEGER NOT NULL,
    brief TEXT DEFAULT '{}',
    content TEXT NOT NULL,
    model TEXT DEFAULT 'mock',
    score REAL DEFAULT 0,
    status TEXT DEFAULT 'draft',
    created_at TEXT DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS qa_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    book_id INTEGER NOT NULL,
    question TEXT NOT NULL,
    route TEXT DEFAULT '',
    retrieved TEXT DEFAULT '[]',
    answer TEXT DEFAULT '',
    citations TEXT DEFAULT '[]',
    created_at TEXT DEFAULT (datetime('now', 'localtime'))
);

CREATE INDEX IF NOT EXISTS idx_chapters_book ON chapters(book_id, idx);
CREATE INDEX IF NOT EXISTS idx_entities_book ON entities(book_id, type);
CREATE INDEX IF NOT EXISTS idx_states_entity ON states(entity_id, chapter_idx);
CREATE INDEX IF NOT EXISTS idx_chunks_book ON chunks(book_id, chapter_idx);
CREATE INDEX IF NOT EXISTS idx_issues_book ON issues(book_id);
CREATE INDEX IF NOT EXISTS idx_threads_book ON threads(book_id, status);
"""


def connect() -> sqlite3.Connection:
    Path(settings.db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(settings.db_path, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


@contextmanager
def get_conn():
    conn = connect()
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with get_conn() as conn:
        conn.executescript(SCHEMA)


def reset_db() -> None:
    path = Path(settings.db_path)
    for suffix in ("", "-wal", "-shm"):
        p = Path(str(path) + suffix)
        if p.exists():
            try:
                p.unlink()
            except OSError:
                pass
    init_db()


def query(sql: str, params: Iterable[Any] = ()) -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute(sql, tuple(params)).fetchall()
        return [dict(r) for r in rows]


def query_one(sql: str, params: Iterable[Any] = ()) -> dict | None:
    rows = query(sql, params)
    return rows[0] if rows else None


def execute(sql: str, params: Iterable[Any] = ()) -> int:
    with get_conn() as conn:
        cur = conn.execute(sql, tuple(params))
        return int(cur.lastrowid or 0)


def execute_many(sql: str, seq: Iterable[Iterable[Any]]) -> None:
    with get_conn() as conn:
        conn.executemany(sql, [tuple(x) for x in seq])
