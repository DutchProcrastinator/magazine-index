"""SQLite schema and connection helpers."""
import os
import sqlite3
from pathlib import Path

DATA_DIR = Path(os.environ.get("MAGINDEX_DATA", "/var/lib/magazine-index"))
CACHE_DIR = Path(os.environ.get("MAGINDEX_CACHE", "/var/cache/magazine-index"))
DB_PATH = DATA_DIR / "magindex.sqlite"

SCHEMA = """
CREATE TABLE IF NOT EXISTS library (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    root TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'magazines'   -- magazines | books
);
CREATE TABLE IF NOT EXISTS series (
    id INTEGER PRIMARY KEY,
    library_id INTEGER NOT NULL REFERENCES library(id),
    name TEXT NOT NULL,
    language TEXT,
    UNIQUE (library_id, name, language)
);
CREATE TABLE IF NOT EXISTS item (
    id INTEGER PRIMARY KEY,
    library_id INTEGER NOT NULL REFERENCES library(id),
    series_id INTEGER NOT NULL REFERENCES series(id),
    relpath TEXT NOT NULL,          -- relative to library.root, '/'-separated
    title TEXT NOT NULL,
    issue TEXT,
    volume INTEGER,
    year INTEGER,
    month INTEGER,
    date_label TEXT,
    size INTEGER NOT NULL,
    mtime REAL NOT NULL,
    phash TEXT NOT NULL,            -- sha1(size + first/last 64 KiB)
    format TEXT,                    -- zip | rar | 7z | pdf (sniffed lazily)
    page_count INTEGER,
    pages TEXT,                     -- JSON list of archive entry names (archives only)
    missing INTEGER NOT NULL DEFAULT 0,
    added_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (library_id, relpath)
);
CREATE INDEX IF NOT EXISTS item_series ON item(series_id);
CREATE INDEX IF NOT EXISTS item_phash ON item(phash);
CREATE TABLE IF NOT EXISTS scan_log (
    id INTEGER PRIMARY KEY,
    library_id INTEGER,
    started_at TEXT NOT NULL DEFAULT (datetime('now')),
    finished_at TEXT,
    summary TEXT
);
"""

DEFAULT_LIBRARIES = [
    ("Magazines", "/srv/storage/6tb/! Magazines", "magazines"),
    ("Guides", "/srv/storage/6tb/! Guides", "books"),
    ("RPG", "/srv/storage/6tb/! RPG", "books"),
]


def connect() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH, timeout=30, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA foreign_keys=ON")
    return con


def init() -> None:
    con = connect()
    con.executescript(SCHEMA)
    if not con.execute("SELECT 1 FROM library").fetchone():
        con.executemany("INSERT INTO library (name, root, kind) VALUES (?,?,?)", DEFAULT_LIBRARIES)
    con.commit()
    con.close()
