"""Local index of archive.org's magazine collection, so /find doesn't have to ask the site.

Lives in its own SQLite file (`sources.sqlite` in the data dir): crawling never locks the app's DB,
and it can be deleted and rebuilt. Holds the items of `magazine_rack` in the wanted languages (settings)
and the unlabelled ones; switching a language on leads to a full crawl at the next run.
CLI: python -m magindex.sources.index [--full]
  Without --full: fetch what changed since the last run; does a full crawl when there is none yet,
  or the last one is older than FULL_DAYS. An interrupted full crawl resumes.
"""
import argparse
import contextlib
import datetime as dt
import json
import random
import sqlite3
import time
import urllib.parse

from .. import db, languages
from . import archive_org, switched_off

FIELDS = ("identifier", "title", "date", "language", "item_size", "subject", "downloads", "collection")
FULL_DAYS = 30
RESUME_DAYS = 2
FILES_DAYS = 30
PAGE = 5000             # full crawl
UPDATE_ROWS = 1000
UPDATE_MAX = 10000      # advancedsearch doesn't page deeper
TOLERANCE = 0.01        # the collection changes while we read it
SCHEMA = """
CREATE TABLE IF NOT EXISTS offer (
    id INTEGER PRIMARY KEY,
    ident TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    date TEXT,
    year INTEGER,                    -- from the title, else from the date
    language TEXT,                   -- JSON, as archive.org has it
    size INTEGER,
    subject TEXT,                    -- JSON list or string
    downloads INTEGER NOT NULL DEFAULT 0,
    collections TEXT,                -- space-separated, says what the magazine is about (browse.py)
    run INTEGER NOT NULL             -- full crawl that saw it last
);
CREATE VIRTUAL TABLE IF NOT EXISTS offer_fts USING fts5(title, content='offer', content_rowid='id');
CREATE TRIGGER IF NOT EXISTS offer_ai AFTER INSERT ON offer BEGIN
    INSERT INTO offer_fts(rowid, title) VALUES (new.id, new.title);
END;
CREATE TRIGGER IF NOT EXISTS offer_ad AFTER DELETE ON offer BEGIN
    INSERT INTO offer_fts(offer_fts, rowid, title) VALUES ('delete', old.id, old.title);
END;
CREATE TRIGGER IF NOT EXISTS offer_au AFTER UPDATE OF title ON offer WHEN old.title IS NOT new.title BEGIN
    INSERT INTO offer_fts(offer_fts, rowid, title) VALUES ('delete', old.id, old.title);
    INSERT INTO offer_fts(rowid, title) VALUES (new.id, new.title);
END;
CREATE TABLE IF NOT EXISTS files (   -- what is inside a multi-issue item, fetched when needed
    ident TEXT PRIMARY KEY,
    files TEXT NOT NULL,             -- JSON [[name, size], ...]
    fetched_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS state (key TEXT PRIMARY KEY, value TEXT);
"""


def scope(langs=languages.BASE) -> str:
    codes = " OR ".join(c for l in langs for c in sorted(languages.CODES[l]))
    return (f"collection:magazine_rack AND (language:({codes} OR mul OR und OR zxx) OR (*:* AND NOT language:[* TO *]))"
            " AND mediatype:texts AND NOT access-restricted-item:true")


class CrawlError(RuntimeError):
    pass


def connect() -> sqlite3.Connection:
    con = sqlite3.connect(db.DATA_DIR / "sources.sqlite", timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.executescript(SCHEMA)
    if "collections" not in {r[1] for r in con.execute("PRAGMA table_info(offer)")}:
        with contextlib.suppress(sqlite3.OperationalError):   # another process was first
            con.execute("ALTER TABLE offer ADD COLUMN collections TEXT")
    return con


def get_state(con, key):
    r = con.execute("SELECT value FROM state WHERE key=?", (key,)).fetchone()
    return json.loads(r[0]) if r else None


def set_state(con, **values):
    con.executemany("INSERT INTO state (key, value) VALUES (?,?) ON CONFLICT (key) DO UPDATE SET value=excluded.value",
                    [(k, json.dumps(v)) for k, v in values.items()])


def _dump(v):
    return json.dumps(v, ensure_ascii=False) if v else None


def _collections(doc) -> str | None:
    """The collections an item is in, without people's favourites lists."""
    found = doc.get("collection") or []
    found = [found] if isinstance(found, str) else found
    return " ".join(c for c in found if not c.startswith("fav-") and c not in ("magazine_rack", "texts")) or None


def upsert(con, docs, run: int) -> None:
    rows = []
    for d in docs:
        o = archive_org.hit_from(d).offer
        rows.append((o.ident, o.title, d.get("date"), o.year, _dump(d.get("language")), o.size,
                     _dump(d.get("subject")), int(d.get("downloads") or 0), _collections(d), run))
    con.executemany(
        "INSERT INTO offer (ident, title, date, year, language, size, subject, downloads, collections, run)"
        " VALUES (?,?,?,?,?,?,?,?,?,?)"
        " ON CONFLICT (ident) DO UPDATE SET title=excluded.title, date=excluded.date, year=excluded.year,"
        " language=excluded.language, size=excluded.size, subject=excluded.subject, downloads=excluded.downloads,"
        " collections=excluded.collections, run=excluded.run", rows)


# ---------- crawling ----------

def _search(q: str, rows: int, page: int = 1) -> dict:
    args = [("q", q), ("rows", rows), ("page", page), ("output", "json"), ("sort[]", "identifier asc")]
    args += [("fl[]", f) for f in FIELDS]
    res = archive_org._get("https://archive.org/advancedsearch.php?" + urllib.parse.urlencode(args))
    if "response" not in res:
        raise CrawlError(f"unexpected answer: {str(res)[:200]}")
    return res["response"]


def _scrape(q: str, count: int, cursor: str | None) -> dict:
    args = {"q": q, "fields": ",".join(FIELDS), "count": count}
    if cursor:
        args["cursor"] = cursor
    return archive_org._get("https://archive.org/services/search/v1/scrape?" + urllib.parse.urlencode(args))


def _today() -> str:
    return dt.datetime.now(dt.timezone.utc).date().isoformat()


def full(con, langs=languages.BASE) -> int:
    """Read the whole collection, then drop what is gone from it."""
    q, langs = scope(langs), sorted(langs)
    job = get_state(con, "full_job")
    if job and (time.time() - job["started"] > RESUME_DAYS * 86400 or job.get("languages", sorted(languages.BASE)) != langs):
        job = None
    if not job:
        # The scrape API caches answers by `count` without looking at the query (seen 2026-12-22):
        # an unusual count avoids other people's answers, and the totals are checked below.
        job = {"run": (get_state(con, "run") or 0) + 1, "started": time.time(), "since": _today(), "cursor": None,
               "count": PAGE + random.randint(1, 999), "seen": 0, "expected": _search(q, 0)["numFound"], "languages": langs}
    slack = max(100, job["expected"] * TOLERANCE)
    while True:
        res = _scrape(q, job["count"], job["cursor"])
        docs, left = res.get("items") or [], res.get("total")
        if left is None or abs(job["expected"] - job["seen"] - left) > slack:   # `total` counts from the cursor on
            set_state(con, full_job=None)
            con.commit()
            raise CrawlError(f"listing says {left} items left, expected {job['expected'] - job['seen']}")
        upsert(con, docs, job["run"])
        job["seen"] += len(docs)
        job["cursor"] = res.get("cursor")
        set_state(con, full_job=job)
        con.commit()
        print(f"{job['seen']}/{job['expected']}", flush=True)
        if not job["cursor"] or not docs:
            break
    if job["expected"] - job["seen"] > slack:
        set_state(con, full_job=None)
        con.commit()
        raise CrawlError(f"listing stopped at {job['seen']} of {job['expected']}")
    gone = con.execute("DELETE FROM offer WHERE run<?", (job["run"],)).rowcount
    set_state(con, run=job["run"], full_job=None, full_at=time.time(), since=job["since"], updated_at=time.time(),
              fields=list(FIELDS), languages=langs)
    con.commit()
    con.execute("INSERT INTO offer_fts(offer_fts) VALUES ('optimize')")
    con.commit()
    print(f"full crawl done: {job['seen']} items, {gone} gone", flush=True)
    return job["seen"]


def update(con, langs=languages.BASE) -> int | None:
    """Fetch what changed since the last run; None when that is too much and a full crawl is needed."""
    today = _today()
    # A day of overlap, because the search index lags behind.
    since = (dt.date.fromisoformat(get_state(con, "since")) - dt.timedelta(days=1)).isoformat()
    q, page, seen = f"{scope(langs)} AND oai_updatedate:[{since} TO 2099-12-31]", 1, 0
    while True:
        res = _search(q, UPDATE_ROWS, page)
        if res["numFound"] > UPDATE_MAX:
            return None
        upsert(con, res["docs"], get_state(con, "run"))
        con.commit()
        seen += len(res["docs"])
        if page * UPDATE_ROWS >= res["numFound"]:
            break
        page += 1
    set_state(con, since=today, updated_at=time.time())
    con.commit()
    print(f"{seen} new or changed since {since}", flush=True)
    return seen


def read_collections(con) -> int:
    """Names of the collections that hold a single magazine: many issues are only titled "September 1955, Vol 28"."""
    args = [("q", "collection:magazine_rack AND mediatype:collection"), ("rows", UPDATE_MAX), ("output", "json")]
    args += [("fl[]", f) for f in ("identifier", "title", "collection")]
    docs = archive_org._get("https://archive.org/advancedsearch.php?" + urllib.parse.urlencode(args))["response"]["docs"]
    parents = {c for d in docs for c in (_collections(d) or "").split()}
    names = {d["identifier"]: str(d.get("title") or "") for d in docs if d["identifier"] not in parents}
    if names:
        set_state(con, collections={"at": time.time(), "names": names})
        con.commit()
    return len(names)


# ---------- use by the app ----------

def status() -> dict | None:
    """{'items': n, 'updated_at': timestamp}, or None until the first full crawl is done."""
    if not (db.DATA_DIR / "sources.sqlite").exists():
        return None
    con = connect()
    try:
        at = get_state(con, "updated_at")
        return at and {"items": con.execute("SELECT COUNT(*) FROM offer").fetchone()[0], "updated_at": at}
    finally:
        con.close()


def _doc(r) -> dict:
    return {"identifier": r["ident"], "title": r["title"], "date": r["date"], "item_size": r["size"],
            "language": json.loads(r["language"]) if r["language"] else None}


def find(words, years=None, language: str = "", limit: int = archive_org.FIND_ROWS):
    """(hits, total) like archive_org.find, from the index. Items without a language label always count."""
    where = ["offer_fts MATCH ?"]
    args = [" ".join('"' + w.replace('"', "") + '"' for w in words)]
    if years:
        where.append("year BETWEEN ? AND ?")
        args += years
    if language in archive_org.LANGS:
        codes = sorted(archive_org.LANGS[language] | {"mul", "und", "zxx"})
        where.append(f"(language IS NULL OR EXISTS (SELECT 1 FROM json_each(offer.language)"
                     f" WHERE lower(value) IN ({','.join('?' * len(codes))})))")
        args += codes
    sql = f"FROM offer_fts JOIN offer ON offer.id=offer_fts.rowid WHERE {' AND '.join(where)}"
    con = connect()
    try:
        total = con.execute(f"SELECT COUNT(*) {sql}", args).fetchone()[0]
        rows = con.execute(f"SELECT offer.* {sql} ORDER BY downloads DESC LIMIT ?", (*args, limit)).fetchall()
    finally:
        con.close()
    return [archive_org.hit_from(_doc(r)) for r in rows], total


def doc_of(ident: str) -> dict | None:
    con = connect()
    try:
        r = con.execute("SELECT * FROM offer WHERE ident=?", (ident,)).fetchone()
        return r and _doc(r)
    finally:
        con.close()


def files(ident: str, changed_at: float = 0) -> list[tuple[str, int]]:
    """archive_org.files, kept until the item changed, or for FILES_DAYS if the caller doesn't know when that was."""
    con = connect()
    try:
        r = con.execute("SELECT files FROM files WHERE ident=? AND fetched_at>?",
                        (ident, changed_at or time.time() - FILES_DAYS * 86400)).fetchone()
        if r:
            return [tuple(f) for f in json.loads(r[0])]
        found = archive_org.files(ident)
        with con:
            con.execute("INSERT OR REPLACE INTO files VALUES (?,?,?)", (ident, json.dumps(found), time.time()))
        return found
    finally:
        con.close()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--full", action="store_true", help="read the whole collection again")
    a = ap.parse_args()
    db.init()
    main_db = db.connect()
    if archive_org.NAME in switched_off(main_db) and not a.full:
        print("archive.org is switched off", flush=True)
        return
    langs = languages.enabled(main_db)
    con = connect()
    full_at = get_state(con, "full_at")
    # A field or language that was added later is only complete after a full crawl.
    if a.full or get_state(con, "full_job") or not full_at or get_state(con, "fields") != list(FIELDS) \
            or (get_state(con, "languages") or sorted(languages.BASE)) != sorted(langs) \
            or time.time() - full_at > FULL_DAYS * 86400:
        full(con, langs)
    elif update(con, langs) is None:
        print("too many changes for an update, doing a full crawl", flush=True)
        full(con, langs)
    known = get_state(con, "collections")
    if not known or time.time() - known["at"] > FULL_DAYS * 86400:
        print(f"{read_collections(con)} collections", flush=True)
    con.close()
    from . import browse
    print(f"{browse.rebuild()} magazines to browse", flush=True)


if __name__ == "__main__":
    main()
