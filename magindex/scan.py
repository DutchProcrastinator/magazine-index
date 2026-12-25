"""Walk library roots and sync the item table.

Items are keyed by (library, relpath). A file whose relpath changed but whose
partial hash matches a missing item is treated as a move, so its id (and any
later OCR/metadata) is kept. Files that disappear are flagged missing, never deleted.

Usage: python -m magindex.scan [library-name ...] | --reparse | --thumbs
"""
import hashlib
import os
import sys
import time

from . import db, meta, pages
from .parse import BOOK_EXTS, parse_path

CHUNK = 64 * 1024


def partial_hash(path: str, size: int) -> str:
    h = hashlib.sha1(str(size).encode())
    with open(path, "rb") as f:
        h.update(f.read(CHUNK))
        if size > 2 * CHUNK:
            f.seek(-CHUNK, os.SEEK_END)
            h.update(f.read(CHUNK))
    return h.hexdigest()


# GameFAQs guides are plain-text archives, not page images: never index them.
SKIP_WORDS = ("gamefaqs",)


def skipped(name: str) -> bool:
    return name.startswith(".") or any(w in name.lower() for w in SKIP_WORDS)


def walk(root: str):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if not skipped(d)]
        for fn in filenames:
            if skipped(fn) or os.path.splitext(fn)[1].lower() not in BOOK_EXTS:
                continue
            full = os.path.join(dirpath, fn)
            yield full, os.path.relpath(full, root).replace(os.sep, "/")


def series_id(con, cache, library_id, name, language):
    key = (name, language)
    if key not in cache:
        row = con.execute(
            "SELECT id FROM series WHERE library_id=? AND name=? AND language IS ?",
            (library_id, name, language)).fetchone()
        if row:
            cache[key] = row[0]
        else:
            cache[key] = con.execute(
                "INSERT INTO series (library_id, name, language) VALUES (?,?,?)",
                (library_id, name, language)).lastrowid
    return cache[key]


def _replaced(con, item_id):
    """The file of an item has other content now: its page list and text no longer apply. The caller also has to
    call pages.forget() after the commit; before it, a cover could still be made with the old page list."""
    con.execute("UPDATE item SET format=NULL, pages=NULL, page_count=NULL WHERE id=?", (item_id,))
    con.execute("DELETE FROM page_text WHERE item_id=?", (item_id,))
    con.execute("DELETE FROM item_ocr WHERE item_id=?", (item_id,))


# A scan that would flag more than this many items AND this share of a library as missing
# is treated as a mount problem and flags nothing.
MAX_MISSING = 200
MAX_MISSING_SHARE = 0.2


def scan_library(con, lib, progress=None) -> dict:
    root = lib["root"]
    stats = {"seen": 0, "new": 0, "updated": 0, "moved": 0, "missing": 0, "errors": 0}
    if not os.path.isdir(root):
        raise FileNotFoundError(f"library root not found: {root}")
    log_id = con.execute("INSERT INTO scan_log (library_id) VALUES (?)", (lib["id"],)).lastrowid
    existing = {r["relpath"]: r for r in con.execute(
        "SELECT id, relpath, size, mtime, phash, missing FROM item WHERE library_id=?", (lib["id"],))}
    seen = set()
    new_files, replaced = [], []
    cache = {}

    for full, rel in walk(root):
        stats["seen"] += 1
        seen.add(rel)
        try:
            st = os.stat(full)
        except OSError:
            stats["errors"] += 1
            continue
        row = existing.get(rel)
        if row and row["size"] == st.st_size and abs(row["mtime"] - st.st_mtime) < 1 and not row["missing"]:
            continue
        try:
            ph = partial_hash(full, st.st_size)
        except OSError:
            stats["errors"] += 1
            continue
        if row:
            if ph != row["phash"]:
                _replaced(con, row["id"])
                replaced.append(row["id"])
            con.execute("UPDATE item SET size=?, mtime=?, phash=?, missing=0 WHERE id=?",
                        (st.st_size, st.st_mtime, ph, row["id"]))
            stats["updated"] += 1
        else:
            new_files.append((rel, st, ph))
        if progress and stats["seen"] % 200 == 0:
            progress(stats)

    # Items no longer on disk -> candidates for move detection.
    # Keyed by partial hash; a list, since identical copies share one hash.
    gone = {}
    for rel, r in existing.items():
        if rel not in seen:
            gone.setdefault(r["phash"], []).append(r)
    for rows in gone.values():  # pop() takes the last: items that were live before long-deleted copies
        rows.sort(key=lambda r: not r["missing"])
    for rel, st, ph in new_files:
        p = parse_path(rel)
        sid = series_id(con, cache, lib["id"], p.series, p.language)
        fields = (sid, rel, p.title, p.issue, p.volume, p.year, p.month, p.date_label, st.st_size, st.st_mtime, ph)
        moved = gone[ph].pop() if gone.get(ph) else None
        if moved:
            con.execute("UPDATE item SET series_id=?, relpath=?, title=?, issue=?, volume=?, year=?, month=?,"
                        " date_label=?, size=?, mtime=?, phash=?, missing=0 WHERE id=?", fields + (moved["id"],))
            meta.apply(con, moved["id"])  # keep manual edits and cover suggestions
            stats["moved"] += 1
        else:
            con.execute("INSERT INTO item (library_id, series_id, relpath, title, issue, volume, year, month,"
                        " date_label, size, mtime, phash) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                        (lib["id"],) + fields)
            stats["new"] += 1
    lost = [r for rows in gone.values() for r in rows if not r["missing"]]
    if len(lost) > MAX_MISSING and len(lost) > len(existing) * MAX_MISSING_SHARE:
        # Probably an empty or half-mounted root, not real deletes: leave the items alone.
        stats["missing_skipped"] = len(lost)
        lost = []
    for r in lost:
        con.execute("UPDATE item SET missing=1 WHERE id=?", (r["id"],))
        stats["missing"] += 1
    # Drop series that no longer have any items.
    con.execute(db.DROP_EMPTY_SERIES + " AND library_id=?", (lib["id"],))
    con.execute("UPDATE scan_log SET finished_at=datetime('now'), summary=? WHERE id=?", (repr(stats), log_id))
    con.commit()
    for i in replaced:
        pages.forget(i)
    return stats


def add_file(con, lib, rel: str) -> int:
    """Index one new file right away (the hourly scan would find it too). Returns the item id."""
    full = os.path.join(lib["root"], *rel.split("/"))
    st, ph, p = os.stat(full), partial_hash(full, os.path.getsize(full)), parse_path(rel)
    con.commit()
    changed = False
    con.execute("BEGIN IMMEDIATE")   # waits for a running scan, which may have added it already
    try:
        row = con.execute("SELECT id, phash FROM item WHERE library_id=? AND relpath=?", (lib["id"], rel)).fetchone()
        if row:
            item_id, changed = row["id"], ph != row["phash"]
            con.execute("UPDATE item SET size=?, mtime=?, phash=?, missing=0 WHERE id=?",
                        (st.st_size, st.st_mtime, ph, item_id))
            if changed:
                _replaced(con, item_id)
        else:
            item_id = con.execute(
                "INSERT INTO item (library_id, series_id, relpath, title, size, mtime, phash) VALUES (?,?,?,?,?,?,?)",
                (lib["id"], series_id(con, {}, lib["id"], p.series, p.language), rel, p.title, st.st_size, st.st_mtime,
                 ph)).lastrowid
        meta.apply(con, item_id)
        con.commit()
    except BaseException:
        con.rollback()
        raise
    if changed:
        pages.forget(item_id)
    return item_id


def scan_all(names=None, progress=None) -> dict:
    db.init()
    con = db.connect()
    results = {}
    for lib in con.execute("SELECT * FROM library ORDER BY id").fetchall():
        if names and lib["name"] not in names:
            continue
        t = time.time()
        try:
            results[lib["name"]] = scan_library(con, lib, progress)
        except FileNotFoundError as e:
            results[lib["name"]] = {"error": str(e)}
        results[lib["name"]]["seconds"] = round(time.time() - t, 1)
    con.close()
    return results


def reparse_all() -> int:
    """Re-run filename parsing for every item (after parser improvements)."""
    db.init()
    con = db.connect()
    caches = {}
    rows = con.execute("SELECT id, library_id, relpath FROM item").fetchall()
    for r in rows:
        p = parse_path(r["relpath"])
        sid = series_id(con, caches.setdefault(r["library_id"], {}), r["library_id"], p.series, p.language)
        con.execute("UPDATE item SET series_id=?, title=? WHERE id=?", (sid, p.title, r["id"]))
        meta.apply(con, r["id"])
    con.execute(db.DROP_EMPTY_SERIES)
    con.commit()
    con.close()
    return len(rows)


def make_thumbs() -> dict:
    """Pregenerate missing cover thumbnails (also fills page counts)."""
    db.init()
    con = db.connect()
    stats = {"done": 0, "failed": 0}
    rows = con.execute("SELECT item.*, library.root FROM item JOIN library ON library.id=item.library_id"
                       " WHERE missing=0 ORDER BY item.id").fetchall()
    todo = [r for r in rows if not pages.thumb_path(r["id"]).exists()]
    print(f"{len(rows)} items, {len(rows) - len(todo)} have thumbs, {len(todo)} to do", file=sys.stderr, flush=True)
    t0 = time.monotonic()
    for n, r in enumerate(todo, 1):
        t = time.monotonic()
        try:
            pages.get_thumb(con, r, os.path.join(r["root"], *r["relpath"].split("/")))
            stats["done"] += 1
            status = "ok"
        except Exception as e:
            stats["failed"] += 1
            status = f"FAILED: {e}"
        el = time.monotonic() - t0
        eta = el / n * (len(todo) - n)
        print(f"[{n}/{len(todo)}] {time.monotonic() - t:5.1f}s {r['size'] / 2**20:6.0f} MB"
              f" | avg {el / n:4.1f}s, ETA {eta / 3600:.1f}h | {r['relpath']} {status}", file=sys.stderr, flush=True)
    con.close()
    return stats


if __name__ == "__main__":
    if sys.argv[1:2] == ["--thumbs"]:
        print("thumbs", make_thumbs())
        sys.exit()
    if sys.argv[1:2] == ["--reparse"]:
        print("reparsed", reparse_all())
        sys.exit()
    for name, res in scan_all(sys.argv[1:] or None, progress=lambda s: print(s, file=sys.stderr)).items():
        print(name, res)
