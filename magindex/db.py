"""SQLite schema and connection helpers."""
import json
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
-- Manual edits. A row overrides the parsed/suggested value of one item field
-- (value NULL = explicitly empty). Survives rescans, reparses and moves.
CREATE TABLE IF NOT EXISTS item_edit (
    item_id INTEGER NOT NULL REFERENCES item(id) ON DELETE CASCADE,
    field TEXT NOT NULL,
    value TEXT,
    edited_at TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (item_id, field)
);
-- Machine suggestions per item and source (e.g. 'cover' = LLM read of the cover).
CREATE TABLE IF NOT EXISTS suggestion (
    item_id INTEGER NOT NULL REFERENCES item(id) ON DELETE CASCADE,
    source TEXT NOT NULL,
    data TEXT NOT NULL,             -- JSON
    model TEXT,
    conflict TEXT,                  -- JSON list of fields that disagree with the item
    dismissed TEXT,                 -- JSON list of conflict fields the user dismissed
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (item_id, source)
);
-- On-demand OCR (magindex/ocr.py): one row per page, page 0-based.
CREATE TABLE IF NOT EXISTS page_text (
    id INTEGER PRIMARY KEY,
    item_id INTEGER NOT NULL REFERENCES item(id) ON DELETE CASCADE,
    page INTEGER NOT NULL,
    text TEXT NOT NULL,
    UNIQUE (item_id, page)
);
CREATE VIRTUAL TABLE IF NOT EXISTS page_fts USING fts5(
    text, content='page_text', content_rowid='id', tokenize='unicode61 remove_diacritics 2');
CREATE TRIGGER IF NOT EXISTS page_text_ai AFTER INSERT ON page_text BEGIN
    INSERT INTO page_fts(rowid, text) VALUES (new.id, new.text);
END;
CREATE TRIGGER IF NOT EXISTS page_text_ad AFTER DELETE ON page_text BEGIN
    INSERT INTO page_fts(page_fts, rowid, text) VALUES ('delete', old.id, old.text);
END;
CREATE TABLE IF NOT EXISTS item_ocr (
    item_id INTEGER PRIMARY KEY REFERENCES item(id) ON DELETE CASCADE,
    status TEXT NOT NULL,           -- running | done | error
    lang TEXT,
    pages_done INTEGER NOT NULL DEFAULT 0,
    page_count INTEGER,
    chars INTEGER,
    seconds INTEGER,
    error TEXT,
    started_at TEXT,
    finished_at TEXT
);
-- Items at archive.org searched for text of our issues (magindex/sources/ocr_text.py).
CREATE TABLE IF NOT EXISTS ocr_lookup (
    ident TEXT PRIMARY KEY,
    checked_at TEXT NOT NULL DEFAULT (datetime('now'))
);
-- LLM summary of an issue's OCR text (worker/summarize.py). data = JSON {summary, contents: [...]}.
CREATE TABLE IF NOT EXISTS item_summary (
    item_id INTEGER PRIMARY KEY REFERENCES item(id) ON DELETE CASCADE,
    data TEXT NOT NULL,
    model TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
-- OCR / summary queue (magindex/jobs.py).
CREATE TABLE IF NOT EXISTS job (
    id INTEGER PRIMARY KEY,
    item_id INTEGER NOT NULL REFERENCES item(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,             -- ocr | summary
    force INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'queued',  -- queued | running | done | error | cancelled | removed
    error TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    started_at TEXT,
    finished_at TEXT
);
CREATE INDEX IF NOT EXISTS job_status ON job(kind, status);
-- Issues offered by outside sites (magindex/sources). Whether one is missing is computed live.
CREATE TABLE IF NOT EXISTS source_item (
    id INTEGER PRIMARY KEY,
    source TEXT NOT NULL,           -- archive.org
    series_id INTEGER NOT NULL REFERENCES series(id) ON DELETE CASCADE,
    ident TEXT NOT NULL,            -- item id at the source
    file TEXT NOT NULL DEFAULT '',  -- file inside a multi-issue item
    title TEXT NOT NULL,
    url TEXT NOT NULL,
    size INTEGER,
    issue TEXT,
    volume INTEGER,
    year INTEGER,
    month INTEGER,
    region TEXT,                    -- us | uk, if the title says so
    seen_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (source, series_id, ident, file)
);
-- Outside sources that are switched off in the settings. What was found there stays stored, but isn't shown.
CREATE TABLE IF NOT EXISTS source_off (source TEXT PRIMARY KEY);
-- Download queue (magindex/download.py). Keeps its own copy of the offer: source_item is refilled weekly.
CREATE TABLE IF NOT EXISTS download (
    id INTEGER PRIMARY KEY,
    source TEXT NOT NULL,
    ident TEXT NOT NULL,
    file TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL,
    url TEXT NOT NULL,
    series_id INTEGER REFERENCES series(id) ON DELETE SET NULL,
    issue TEXT,
    volume INTEGER,
    year INTEGER,
    month INTEGER,
    region TEXT,
    status TEXT NOT NULL DEFAULT 'queued',  -- queued | running | done | error | cancelled | deleted | removed (failed, taken off the list)
    bytes_done INTEGER NOT NULL DEFAULT 0,
    size INTEGER,                   -- of the file itself, known once it starts
    error TEXT,
    relpath TEXT,                   -- where it was filed, relative to the library root
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    started_at TEXT,
    finished_at TEXT
);
CREATE INDEX IF NOT EXISTS download_status ON download(status);
-- Reading state (magindex/reading.py). updated_at: milliseconds.
CREATE TABLE IF NOT EXISTS reading (
    item_id INTEGER PRIMARY KEY REFERENCES item(id) ON DELETE CASCADE,
    page INTEGER NOT NULL DEFAULT 0,    -- last page seen, 0-based (EPUB: chapter)
    total INTEGER NOT NULL DEFAULT 0,
    pos REAL NOT NULL DEFAULT 0,        -- share of the page scrolled (EPUB)
    done INTEGER NOT NULL DEFAULT 0,
    later INTEGER NOT NULL DEFAULT 0,   -- on the "read later" list
    updated_at INTEGER NOT NULL
);
-- Duplicate scans (magindex/duplicates.py): picture hash per page, and which scan the user wants to keep.
CREATE TABLE IF NOT EXISTS page_hash (
    item_id INTEGER PRIMARY KEY REFERENCES item(id) ON DELETE CASCADE,
    phash TEXT NOT NULL,            -- item.phash when it was read
    hashes TEXT NOT NULL,           -- JSON list of dHashes, one per page
    width INTEGER,                  -- of the middle page in pixels (archives only)
    height INTEGER
);
CREATE TABLE IF NOT EXISTS dupe_choice (
    item_id INTEGER PRIMARY KEY REFERENCES item(id) ON DELETE CASCADE,
    keep INTEGER NOT NULL,
    chosen_at TEXT NOT NULL DEFAULT (datetime('now'))
);
-- Deleted issues (magindex/trash.py). A row lasts until the file is restored or removed for good.
CREATE TABLE IF NOT EXISTS deletion (
    id INTEGER PRIMARY KEY,         -- also the file's folder inside .trash
    item_id INTEGER NOT NULL REFERENCES item(id),
    library_id INTEGER NOT NULL REFERENCES library(id),
    relpath TEXT NOT NULL,          -- where it was
    size INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'queued',  -- queued | trashed | restoring | purging | failed (still in place)
    error TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    trashed_at TEXT
);
-- What language_check.py found; a row counts as long as the file is the same.
CREATE TABLE IF NOT EXISTS item_language (
    item_id INTEGER PRIMARY KEY REFERENCES item(id),
    phash TEXT,
    language TEXT,                  -- NULL: a wanted one, a mixture, or not enough text
    source TEXT NOT NULL,           -- text | sample | unclear (looked at pages, couldn't tell)
    trashed INTEGER NOT NULL DEFAULT 0,   -- moved to the trash for it once; not again after restoring
    checked_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS setting (key TEXT PRIMARY KEY, value TEXT NOT NULL);   -- value: JSON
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


def get_setting(con, key: str, default=None):
    r = con.execute("SELECT value FROM setting WHERE key=?", (key,)).fetchone()
    return json.loads(r[0]) if r else default


def set_setting(con, key: str, value) -> None:
    con.execute("INSERT INTO setting (key, value) VALUES (?,?) ON CONFLICT (key) DO UPDATE SET value=excluded.value",
                (key, json.dumps(value)))
    con.commit()


# Columns added after the first release: (table, column, type).
COLUMNS = [
    ("item", "kind", "TEXT"),          # regular | special | annual | supplement
    ("item", "cover_story", "TEXT"),
    ("item", "cover_lines", "TEXT"),   # JSON list
    ("item", "tags", "TEXT"),          # comma-separated
    ("item", "notes", "TEXT"),
    ("reading", "share", "REAL NOT NULL DEFAULT 0"),   # how much of the item was read, 0-1
    # A magazine that isn't in the library yet, while series_id is NULL.
    ("download", "name", "TEXT"),
    ("download", "language", "TEXT"),
    ("item_ocr", "source", "TEXT"),    # NULL = read here, else archive.org/<item>/<file> the text came from
    ("deletion", "reason", "TEXT"),    # NULL: deleted by the user
    ("series", "publisher", "TEXT"),
    ("series", "country", "TEXT"),
    ("series", "frequency", "TEXT"),
    ("series", "description", "TEXT"),
    ("series", "url", "TEXT"),
    ("series", "run", "TEXT"),          # years published, e.g. "July 1993 – "
    ("series", "genres", "TEXT"),       # comma-separated, from GENRES (free values allowed)
    ("series", "not_names", "TEXT"),    # comma-separated: offers with one of these in the name are another magazine
]
SERIES_META = ("publisher", "country", "frequency", "run", "description", "url", "genres", "not_names")
# Suggested series genres (series.genres), grouped for the edit form and the overview filter.
GENRES = {
    "Platform": ["PC", "Nintendo", "PlayStation", "Sega", "Xbox", "Multi-format", "Atari", "Commodore & Amiga",
                 "Apple & Mac", "Sinclair", "Handheld", "Arcade", "3DO & other"],
    "Type": ["News & reviews", "Official magazine", "Tips & cheats", "Retro", "Trade & industry",
             "Developer", "Company newsletter", "Computing", "Online & internet"],
    # Other subjects. No commas: series.genres is comma-separated.
    "Subject": ["Electronics & radio", "Music & audio", "Film & television", "Photography", "Science", "History",
                "Comics & manga", "Board games & role-playing", "Cars & transport", "Sports",
                "News & politics", "Business", "Nature & travel", "House & garden", "Food", "Health & fitness",
                "Fashion & lifestyle", "Art & design", "Children", "Hobby & outdoors", "Humour", "Literature"],
}


def split_genres(s) -> list[str]:
    return [g.strip() for g in (s or "").split(",") if g.strip()]
# Series rows without items are dropped after scans, unless they carry metadata.
DROP_EMPTY_SERIES = ("DELETE FROM series WHERE id NOT IN (SELECT series_id FROM item)"
                     " AND COALESCE(" + ", ".join(SERIES_META) + ") IS NULL")


def init() -> None:
    con = connect()
    con.executescript(SCHEMA)
    for table, col, typ in COLUMNS:
        if col not in {r[1] for r in con.execute(f"PRAGMA table_info({table})")}:
            con.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")
    if not con.execute("SELECT 1 FROM library").fetchone():
        con.executemany("INSERT INTO library (name, root, kind) VALUES (?,?,?)", DEFAULT_LIBRARIES)
    con.commit()
    con.close()
