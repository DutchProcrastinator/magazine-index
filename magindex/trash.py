"""Deleting issues (table `deletion`): files go to a trash folder first and can be put back.

The web app only queues (`enqueue`, `request`); this worker does the work as its own service, because the app
can't write to the library: python -m magindex.trash. A deleted file moves to <library root>/.trash/<id>/
(scans skip folders that start with a dot) and is removed for good after KEEP_DAYS, or earlier from /trash.
Every step can be repeated after a crash: it looks at where the file is.
"""
import errno
import fcntl
import os
import sqlite3
import sys
import time

from . import db, scan

FOLDER = ".trash"
LOG_NAME = "sort-deletes-app.tsv"   # in the library root: path of each file removed for good
KEEP_DAYS = int(os.environ.get("MAGINDEX_TRASH_DAYS", "30"))   # 0: until removed by hand
IDLE_SLEEP = 1
EXPIRE_EVERY = 600
PENDING = ("queued", "restoring", "purging")


class Failed(Exception):
    """Shown on /trash."""


# ---------- used by the app ----------

def enqueue(con, item_ids, reason: str | None = None) -> int:
    """Queue items for the trash; returns how many. Items that are gone or already queued are left out."""
    n = 0
    for i in dict.fromkeys(item_ids):
        item = con.execute("SELECT * FROM item WHERE id=? AND missing=0", (i,)).fetchone()
        if not item or con.execute("SELECT 1 FROM deletion WHERE item_id=? AND status='queued'", (i,)).fetchone():
            continue
        con.execute("DELETE FROM deletion WHERE item_id=? AND status='failed'", (i,))
        con.execute("INSERT INTO deletion (item_id, library_id, relpath, size, reason) VALUES (?,?,?,?,?)",
                    (i, item["library_id"], item["relpath"], item["size"], reason))
        n += 1
    con.commit()
    return n


def request(con, ids, action: str) -> int:
    """'restore' or 'purge' files in the trash; 'dismiss' forgets deletes that failed (the file is still in place)."""
    n = 0
    for i in ids:
        if action == "dismiss":
            cur = con.execute("DELETE FROM deletion WHERE id=? AND status='failed'", (i,))
        else:
            cur = con.execute("UPDATE deletion SET status=?, error=NULL WHERE id=? AND status='trashed'",
                              ({"restore": "restoring", "purge": "purging"}[action], i))
        n += cur.rowcount
    con.commit()
    return n


def pending(con) -> int:
    return con.execute(f"SELECT COUNT(*) FROM deletion WHERE status IN {PENDING}").fetchone()[0]


def count(con) -> int:
    return con.execute("SELECT COUNT(*) FROM deletion").fetchone()[0]


def listing(con) -> list[dict]:
    """Per magazine, the last deleted first: {'name', 'rows', 'size'}."""
    groups = {}
    for r in con.execute("""
            SELECT d.*, item.title, series.name AS series, date(d.trashed_at, 'localtime') AS trashed_local
            FROM deletion d JOIN item ON item.id=d.item_id JOIN series ON series.id=item.series_id
            ORDER BY d.id DESC"""):
        g = groups.setdefault(r["series"], {"name": r["series"], "rows": [], "size": 0})
        g["rows"].append(r)
        g["size"] += r["size"]
    for g in groups.values():
        g["rows"].sort(key=lambda r: r["relpath"])
    return list(groups.values())


# ---------- worker ----------

def _paths(row):
    """(where it was, its own folder in the trash, the file in there)"""
    parts = row["relpath"].split("/")
    hold = os.path.join(row["root"], FOLDER, str(row["id"]))
    return os.path.join(row["root"], *parts), hold, os.path.join(hold, parts[-1])


def _prune(root: str, relpath: str):
    """Remove the folders that became empty, but never a top folder such as "! English"."""
    parts = relpath.split("/")[:-1]
    while len(parts) > 1:
        try:
            os.rmdir(os.path.join(root, *parts))
        except OSError:   # not empty
            return
        parts.pop()


def _rmdir(path):
    try:
        os.rmdir(path)
    except OSError:
        pass


def _download_status(con, row, old: str, new: str):
    """A deleted download can be picked again at its source."""
    con.execute("UPDATE download SET status=? WHERE status=? AND relpath=?"
                " AND series_id IN (SELECT id FROM series WHERE library_id=?)",
                (new, old, row["relpath"], row["library_id"]))


def to_trash(con, row):
    path, hold, held = _paths(row)
    if not os.path.isfile(held):
        if not os.path.isfile(path):
            raise Failed("the file isn’t there (any more)")
        if os.path.getsize(path) != row["size"]:
            raise Failed("the file has changed since the last scan")
        os.makedirs(hold, exist_ok=True)
        try:
            os.rename(path, held)
        except OSError:
            _rmdir(hold)
            raise
    _prune(row["root"], row["relpath"])
    # Not when a scan has already given this item another file.
    con.execute("UPDATE item SET missing=1 WHERE id=? AND relpath=?", (row["item_id"], row["relpath"]))
    con.execute("UPDATE job SET status='cancelled', finished_at=datetime('now') WHERE item_id=? AND status='queued'",
                (row["item_id"],))
    _download_status(con, row, "done", "deleted")
    con.execute("UPDATE deletion SET status='trashed', error=NULL, trashed_at=datetime('now') WHERE id=?", (row["id"],))
    con.commit()


def restore(con, row):
    path, hold, held = _paths(row)
    if os.path.isfile(held):
        if os.path.lexists(path):
            raise Failed("another file has taken its place")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        os.rename(held, path)
    elif not os.path.isfile(path):
        raise Failed("the file isn’t in the trash folder any more")
    _rmdir(hold)
    scan.add_file(con, {"id": row["library_id"], "root": row["root"]}, row["relpath"])
    _download_status(con, row, "deleted", "done")
    con.execute("DELETE FROM deletion WHERE id=?", (row["id"],))
    con.commit()


def purge(con, row):
    path, hold, held = _paths(row)
    if not os.path.isdir(row["root"]):
        raise Failed("library folder not found")
    if os.path.isfile(held):
        os.remove(held)
        try:
            with open(os.path.join(row["root"], LOG_NAME), "a", encoding="utf-8") as f:
                f.write(path + "\n")
        except OSError as e:
            print(f"couldn't write {LOG_NAME}: {e}", file=sys.stderr, flush=True)
    _rmdir(hold)
    con.execute("DELETE FROM deletion WHERE id=?", (row["id"],))
    con.commit()


STEPS = {"queued": to_trash, "restoring": restore, "purging": purge}


def _explain(e: Exception) -> str:
    if isinstance(e, OSError) and e.errno in (errno.EACCES, errno.EPERM, errno.EROFS):
        return "the app has no permission to change this folder"
    return str(e) or repr(e)


def run_next(con) -> bool:
    """Handle the oldest request; False when there is none."""
    row = con.execute(f"SELECT deletion.*, library.root FROM deletion JOIN library ON library.id=deletion.library_id"
                      f" WHERE status IN {PENDING} ORDER BY deletion.id LIMIT 1").fetchone()
    if not row:
        return False
    try:
        STEPS[row["status"]](con, row)
        print(f"{row['status']}: {row['relpath']}", flush=True)
    except sqlite3.OperationalError:   # a long scan holds the database: the step is done again
        con.rollback()
        raise
    except (Failed, OSError) as e:
        con.rollback()
        print(f"{row['status']} failed: {row['relpath']}: {e!r}", file=sys.stderr, flush=True)
        con.execute("UPDATE deletion SET status=?, error=? WHERE id=?",
                    ("failed" if row["status"] == "queued" else "trashed", _explain(e), row["id"]))
        con.commit()
    return True


def expire(con, days: int | None = None):
    days = KEEP_DAYS if days is None else days
    if days > 0:   # one that can't be removed is tried again at the next round
        con.execute("UPDATE deletion SET status='purging' WHERE status='trashed'"
                    " AND trashed_at < datetime('now', ?)", (f"-{days} days",))
        con.commit()


def main():
    db.init()
    lock = open(db.DATA_DIR / "trash.lock", "a")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise SystemExit("another trash worker is running")
    con, expired = db.connect(), None
    while True:
        try:
            if expired is None or time.monotonic() - expired > EXPIRE_EVERY:
                expire(con)
                expired = time.monotonic()
            if not run_next(con):
                time.sleep(IDLE_SLEEP)
        except Exception as e:  # noqa: BLE001 - keep the worker alive
            print(f"trash worker: {e!r}", file=sys.stderr, flush=True)
            time.sleep(5)


if __name__ == "__main__":
    main()
