"""Download queue (table `download`): fetches missing issues from outside sources into the library.

The web app only queues (`enqueue`); the worker runs as its own service, the only one that may write
to the library: python -m magindex.download. One file at a time: download to the local disk
(resumable), check size and MD5, then copy into the series' folder. Existing files are never replaced.
"""
import contextlib
import fcntl
import hashlib
import http.client
import os
import re
import shutil
import sqlite3
import sys
import time
import urllib.error
from collections import Counter

from . import db, meta, scan, sources
from .parse import MONTH_NAMES

IDLE_SLEEP = 5
ATTEMPTS = 5                # in a row without receiving anything
KEEP_FREE = 3 * 2**30       # on the local disk and on the library disk
CHUNK = 1 << 20
PROGRESS_SECONDS = 2
RETRY_PAUSE = 15            # seconds, longer after each failure in a row
ERROR_PART_DAYS = 7         # how long a failed download's partial file waits for a retry
LOG_NAME = "sort-downloads.tsv"   # in the library root: url<TAB>path
# The Google Drive backup starts at 03:00 and has priority on the library disk.
QUIET = os.environ.get("MAGINDEX_DOWNLOAD_QUIET", "03:00-06:00")
MAGIC = {"pdf": (b"%PDF",), "cbz": (b"PK", b"Rar!", b"7z"), "cbr": (b"Rar!", b"PK", b"7z"), "cb7": (b"7z", b"PK", b"Rar!")}


class Failed(Exception):
    """Won't work by trying again."""


class Stopped(Exception):
    """Cancelled by the user, or the quiet hours began."""


# ---------- queue (used by the app) ----------

def enqueue(con, series_id: int, picks) -> int:
    """Queue offers of a series, given as (source, ident, file). Returns how many were added."""
    n, off = 0, sources.switched_off(con)
    for source, ident, file in picks:
        o = con.execute("SELECT * FROM source_item WHERE series_id=? AND source=? AND ident=? AND file=?",
                        (series_id, source, ident, file)).fetchone()
        if not o or source in off or not can_download(source):
            continue
        # The same file, or another copy of the same issue, is already on its way.
        if con.execute("SELECT 1 FROM download WHERE status IN ('queued','running') AND series_id=?1 AND"
                       " ((source=?2 AND ident=?3 AND file=?4) OR ((?5 IS NOT NULL OR ?8 IS NOT NULL) AND issue IS ?5"
                       " AND volume IS ?6 AND year IS ?7 AND month IS ?8))",
                       (series_id, source, ident, file, o["issue"], o["volume"], o["year"], o["month"])).fetchone():
            continue
        old = con.execute("SELECT id FROM download WHERE status IN ('error','cancelled') AND series_id=? AND source=?"
                          " AND ident=? AND file=? ORDER BY id DESC", (series_id, source, ident, file)).fetchone()
        if old:
            n += retry(con, old["id"])
            continue
        con.execute("INSERT INTO download (source, ident, file, title, url, series_id, issue, volume, year, month, region)"
                    " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (source, ident, file, o["title"], o["url"], series_id, o["issue"], o["volume"], o["year"],
                     o["month"], o["region"]))
        n += 1
    con.commit()
    return n


def cancel(con, download_id: int) -> bool:
    """Also stops a running one: the worker notices within a few seconds."""
    cur = con.execute("UPDATE download SET status='cancelled', finished_at=datetime('now')"
                      " WHERE id=? AND status IN ('queued','running')", (download_id,))
    con.commit()
    return cur.rowcount > 0


def retry(con, download_id: int) -> bool:
    cur = con.execute("UPDATE download SET status='queued', error=NULL, started_at=NULL, finished_at=NULL"
                      " WHERE id=? AND status IN ('error','cancelled')", (download_id,))
    con.commit()
    return cur.rowcount > 0


def states(con, series_id: int) -> dict:
    """{(source, ident, file): latest download row}"""
    return {(r["source"], r["ident"], r["file"]): r
            for r in con.execute("SELECT * FROM download WHERE series_id=? ORDER BY id", (series_id,))}


def can_download(source: str) -> bool:
    """False for sites that only show what they have, such as RetroMags (downloads are for members)."""
    from .sources.find import SOURCES
    return getattr(SOURCES.get(source), "downloads", True)


def best_offer(offers):
    """None when no copy can be downloaded here. The copy to take by default: the largest up to 1 GB (sizes of single items include derived files)."""
    def rank(o):
        size = o["size"] or 0
        return (size <= 2**30, size if size <= 2**30 else -size)
    return max((o for o in offers if can_download(o["source"])), key=rank, default=None)


def label(row, series: str | None) -> str:
    date = " ".join(str(x) for x in (MONTH_NAMES[row["month"] or 0], row["year"]) if x)
    num = (f"Vol. {row['volume']} " if row["volume"] else "") + (f"#{row['issue']}" if row["issue"] else "")
    if not series or not (num or row["month"]):
        return row["title"]
    return f"{series} {num}".strip() + (f" ({date})" if date else "")


def quiet_until(now=None) -> str | None:
    """'06:00' during the quiet hours, else None."""
    if not QUIET:
        return None
    start, end = QUIET.split("-")
    t = time.strftime("%H:%M", now or time.localtime())
    inside = start <= t < end if start <= end else t >= start or t < end
    return end if inside else None


def listing(con, limit=200) -> list[dict]:
    rows = con.execute("""
        SELECT d.*, s.name AS series, i.id AS item_id, datetime(d.created_at, 'localtime') AS created_local,
               datetime(d.finished_at, 'localtime') AS finished_local
        FROM download d LEFT JOIN series s ON s.id=d.series_id
        LEFT JOIN item i ON i.relpath=d.relpath AND i.library_id=s.library_id
        ORDER BY d.status='running' DESC, d.status='queued' DESC,
                 CASE WHEN d.status='queued' THEN d.id END, d.finished_at DESC, d.id DESC LIMIT ?""", (limit,))
    return [dict(r, label=label(r, r["series"])) for r in rows]


def overview(con) -> dict:
    """Same shape as the job kinds in jobs.overview()."""
    running = [{"name": label(r, r["series"]), "url": r["url"], "bytes_done": r["bytes_done"], "size": r["size"],
                "seconds": r["seconds"]} for r in con.execute(
        "SELECT d.*, s.name AS series, CAST(strftime('%s','now') - strftime('%s', d.started_at) AS INTEGER) AS seconds"
        " FROM download d LEFT JOIN series s ON s.id=d.series_id WHERE d.status='running'")]
    counts = dict(con.execute("SELECT status, COUNT(*) FROM download WHERE status='queued'"
                              " OR finished_at > datetime('now', '-1 day') GROUP BY status").fetchall())
    until = quiet_until()
    return {"running": running, "queued": counts.get("queued", 0), "held": 0, "done_today": counts.get("done", 0),
            "failed_today": counts.get("error", 0), "eta_minutes": None,
            "note": f"paused until {until} for the Drive backup" if until and counts.get("queued") else None}


# ---------- where an issue goes ----------

def clean_name(s: str) -> str:
    """Safe on NTFS and SMB."""
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", s)
    return re.sub(r"\s+", " ", s).strip(" .")[:150].strip(" .")


def file_name(series: str, row, remote: str) -> str:
    ext = remote.rsplit(".", 1)[-1].lower()
    date = " ".join(str(x) for x in (MONTH_NAMES[row["month"] or 0], row["year"]) if x)
    if row["issue"] or row["month"]:
        num = re.match(r"(\d*)(.*)", row["issue"] or "")
        name = series + (f" Vol. {row['volume']}" if row["volume"] else "")
        name += f" Issue {num[1].zfill(3)}{num[2]}" if row["issue"] else ""
        name += f" ({date})" if date else ""
    else:   # nothing to go by: keep the source's own name
        name = re.sub(r"\.(?:pdf|cb[rz7])$", "", row["title"], flags=re.I).replace("_", " ")
        if series.lower() not in name.lower():
            name = f"{series} - {name}"
    return f"{clean_name(name)}.{ext}"


def year_between(items, row) -> int | None:
    """The year of an undated issue when its nearest numbered neighbours on both sides share one."""
    if row["year"] or row["volume"] or not (row["issue"] or "").isdigit():
        return row["year"]
    n = int(row["issue"])
    known = [(int(i["issue"]), i["year"]) for i in items if (i["issue"] or "").isdigit() and i["year"]]
    below, above = [k for k in known if k[0] < n], [k for k in known if k[0] > n]
    if below and above and max(below)[1] == min(above)[1]:
        return min(above)[1]
    return None


def folder(con, series_id: int, year: int | None) -> str:
    """Where the series keeps its regular issues of that year, relative to the library root."""
    dirs, same_year = Counter(), Counter()
    for r in con.execute("SELECT relpath, year FROM item WHERE series_id=? AND missing=0"
                         " AND COALESCE(kind, 'regular')='regular'", (series_id,)):
        parts = r["relpath"].split("/")[:-1]
        if len(parts) < 2 or not parts[0].startswith("!"):
            continue
        dirs[tuple(parts)] += 1
        if year and r["year"] == year:
            same_year[tuple(parts)] += 1
    if not dirs:
        raise Failed("the series has no folder in the library yet")
    if same_year:
        return "/".join(same_year.most_common(1)[0][0])
    tops = Counter()
    for d, n in dirs.items():
        tops[d[:2]] += n
    top = tops.most_common(1)[0][0]
    by_year = sum(n for d, n in dirs.items() if len(d) > 2 and re.fullmatch(r"(?:19|20)\d\d", d[2]))
    return "/".join(top + ((str(year),) if year and by_year * 2 > sum(dirs.values()) else ()))


# ---------- worker ----------

def _source(name):
    from .sources.find import SOURCES
    if name not in SOURCES:
        raise Failed(f"unknown source {name}")
    return SOURCES[name]


def part_dir():
    d = db.CACHE_DIR / "downloads"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _progress(con, row_id: int, done: int):
    """Store the progress; Stopped when the user cancelled it or the quiet hours began."""
    try:
        cur = con.execute("UPDATE download SET bytes_done=? WHERE id=? AND status='running'", (done, row_id))
        con.commit()
    except sqlite3.OperationalError:   # a scan is writing: try again next time
        con.rollback()
    else:
        if not cur.rowcount:
            raise Stopped("cancelled")
    if quiet_until():
        raise Stopped("quiet hours")


def _need_space(path, size: int):
    if shutil.disk_usage(path).free - size < KEEP_FREE:
        raise Failed(f"not enough free space on {path}")


def fetch(con, src, row, remote: dict, part) -> None:
    """Download into `part`, continuing where an earlier attempt stopped, and check it."""
    size, failures = remote["size"], 0
    _need_space(part.parent, max(0, (size or 0) - (part.stat().st_size if part.exists() else 0)))
    while True:
        have = part.stat().st_size if part.exists() else 0
        if size and have > size:
            part.unlink()
            have = 0
        if size and have == size:
            break
        start = have
        try:
            with src.open_file(row["ident"], remote["name"], have) as r:
                if have and (r.status != 206 or not (r.headers.get("Content-Range") or "").startswith(f"bytes {have}-")):
                    have = start = 0   # the server starts over
                length = r.headers.get("Content-Length")
                expected = have + int(length) if length else None
                shown = 0.0
                with open(part, "ab" if have else "wb") as f:
                    while block := r.read(1 << 16):   # small, so a slow server doesn't delay a cancel
                        f.write(block)
                        have += len(block)
                        if time.monotonic() - shown > PROGRESS_SECONDS:
                            _progress(con, row["id"], have)
                            shown = time.monotonic()
            if have == (size or expected or have):
                break
            raise ConnectionError(f"connection closed at {have} of {size or expected} bytes")
        except urllib.error.HTTPError as e:
            if e.code not in (408, 416, 429, 500, 502, 503, 504):
                raise Failed(f"{row['source']} answered {e.code} {e.reason}")
            if e.code == 416:
                part.unlink(missing_ok=True)
            error, wait = e, e.headers.get("Retry-After") or ""
        except (OSError, http.client.HTTPException) as e:   # URLError and timeouts are OSErrors
            if getattr(e, "errno", None) == 28:
                raise Failed("the local disk is full")
            error, wait = e, ""
        failures = 1 if have > start else failures + 1
        if failures >= ATTEMPTS:
            raise error
        until = time.monotonic() + (min(int(wait), 900) if wait.isdigit() else RETRY_PAUSE * failures)
        while time.monotonic() < until:
            _progress(con, row["id"], have)
            time.sleep(min(PROGRESS_SECONDS, max(0, until - time.monotonic())))
    _progress(con, row["id"], have)
    check(part, remote)


def check(part, remote: dict):
    with open(part, "rb") as f:
        head = f.read(1024)
        f.seek(0)
        md5 = hashlib.file_digest(f, "md5").hexdigest() if remote["md5"] else None
    ext = remote["name"].rsplit(".", 1)[-1].lower()
    ok = b"%PDF" in head if ext == "pdf" else head.startswith(MAGIC[ext])
    if md5 != remote["md5"] or not ok:
        part.unlink()   # don't resume from a bad file
        raise Failed("the file is damaged (checksum differs)" if md5 != remote["md5"] else f"not a real {ext} file")


def place(part, root: str, rel: str) -> None:
    """Copy into the library under a hidden name, then give it its real name unless that exists."""
    dest = os.path.join(root, *rel.split("/"))
    parent, name = os.path.split(dest)
    size = os.path.getsize(part)
    _need_space(root, size)
    os.makedirs(parent, exist_ok=True)
    if name.lower() in (n.lower() for n in os.listdir(parent)):
        raise Failed(f"{rel} already exists")
    tmp = os.path.join(parent, f".{name}.part")   # scans skip dotfiles
    try:
        with open(part, "rb") as src, open(tmp, "wb") as out:
            shutil.copyfileobj(src, out, CHUNK)
            out.flush()
            os.fsync(out.fileno())
        if os.path.getsize(tmp) != size:
            raise OSError("copy into the library is incomplete")
        try:
            os.link(tmp, dest)   # unlike rename, fails when dest exists
        except FileExistsError:
            raise Failed(f"{rel} already exists")
    finally:
        with contextlib.suppress(OSError):
            os.unlink(tmp)


def register(con, lib, rel: str, row) -> int:
    """Add the file to the index with the number and date the source gave it."""
    item_id = scan.add_file(con, lib, rel)
    item = con.execute("SELECT * FROM item WHERE id=?", (item_id,)).fetchone()
    if row["issue"] or row["month"]:
        want = {f: row[f] for f in ("issue", "volume", "year", "month")
                if row[f] is not None and str(row[f]).lstrip("0") != str(item[f] or "").lstrip("0")}
        if item["kind"] not in (None, "regular"):
            want["kind"] = "regular"
        if want:
            meta.set_fields(con, item_id, want)
            con.commit()
    return item_id


def run(con, row) -> str:
    """Download and file one row; returns its path relative to the library root."""
    series = con.execute("SELECT * FROM series WHERE id=?", (row["series_id"],)).fetchone()
    if not series:
        raise Failed("the series is no longer in the library")
    lib = con.execute("SELECT * FROM library WHERE id=?", (series["library_id"],)).fetchone()
    base, region = sources.base_name(series["name"])
    items = con.execute("SELECT issue, volume, year, month FROM item WHERE series_id=? AND missing=0"
                        " AND COALESCE(kind, 'regular')='regular'", (series["id"],)).fetchall()
    if sources._status(row, items, region, False) == "have":
        raise Failed("already in the library")
    row = dict(row, year=year_between(items, row))
    where = folder(con, series["id"], row["year"])
    # An unmounted disk leaves an empty folder: don't fill the container's own disk.
    if not os.path.isdir(os.path.join(lib["root"], *where.split("/")[:2])):
        raise Failed(f"library folder not found: {where}")
    src = _source(row["source"])
    try:
        remote = src.pick_file(row["ident"], row["file"], base, row["issue"], row["volume"], row["year"], row["month"])
    except LookupError as e:
        raise Failed(str(e))
    con.execute("UPDATE download SET size=? WHERE id=?", (remote["size"], row["id"]))
    con.commit()
    part = part_dir() / f"{row['id']}.part"
    fetch(con, src, row, remote, part)
    rel = f"{where}/{file_name(series['name'], row, remote['name'])}"
    place(part, lib["root"], rel)
    con.execute("UPDATE download SET relpath=? WHERE id=?", (rel, row["id"]))
    con.commit()
    part.unlink()
    try:
        with open(os.path.join(lib["root"], LOG_NAME), "a", encoding="utf-8") as f:
            f.write(f"{row['url']}\t{os.path.join(lib['root'], rel)}\n")
    except OSError as e:
        print(f"couldn't write {LOG_NAME}: {e}", file=sys.stderr, flush=True)
    try:
        register(con, lib, rel, row)
    except sqlite3.OperationalError as e:   # the file is in place: the hourly scan adds it
        print(f"not indexed yet ({e}): {rel}", file=sys.stderr, flush=True)
    return rel


def finish(con, row_id: int, status: str, error=None):
    for _ in range(20):   # a long scan can hold the database
        try:
            con.rollback()
            con.execute("UPDATE download SET status=?, error=?, finished_at=CASE WHEN ?='queued' THEN NULL"
                        " ELSE datetime('now') END WHERE id=? AND status='running'",
                        (status, error and str(error)[:500], status, row_id))
            con.commit()
            return
        except sqlite3.OperationalError:
            time.sleep(5)


def run_next(con) -> bool:
    """Handle the oldest queued download; False when there is nothing to do (now)."""
    if quiet_until():
        return False
    row = con.execute("SELECT * FROM download WHERE status='queued' ORDER BY id LIMIT 1").fetchone()
    if not row:
        return False
    cur = con.execute("UPDATE download SET status='running', started_at=datetime('now') WHERE id=? AND status='queued'",
                      (row["id"],))
    con.commit()
    if not cur.rowcount:
        return True
    print(f"[{row['id']}] {row['title']} ({row['url']})", flush=True)
    try:
        rel = run(con, row)
    except Stopped as e:
        print(f"[{row['id']}] stopped: {e}", flush=True)
        finish(con, row["id"], "queued")   # no effect on a cancelled one
    except Exception as e:  # noqa: BLE001 - shown on the Jobs page
        print(f"[{row['id']}] failed: {e!r}", file=sys.stderr, flush=True)
        finish(con, row["id"], "error", e if str(e) else repr(e))
    else:
        print(f"[{row['id']}] filed as {rel}", flush=True)
        finish(con, row["id"], "done")
    return True


def clean_parts(con):
    """Remove partial files that no download needs any more."""
    keep = {f"{r[0]}.part" for r in con.execute(
        "SELECT id FROM download WHERE status IN ('queued','running')"
        f" OR (status='error' AND finished_at > datetime('now', '-{ERROR_PART_DAYS} days'))")}
    for p in part_dir().glob("*.part"):
        if p.name not in keep:
            p.unlink()


def main():
    db.init()
    lock = open(db.DATA_DIR / "download.lock", "a")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise SystemExit("another download worker is running")
    con = db.connect()
    con.execute("UPDATE download SET status='queued' WHERE status='running'")   # interrupted by a restart
    con.commit()
    while True:
        try:
            if not run_next(con):
                clean_parts(con)
                time.sleep(IDLE_SLEEP)
        except Exception as e:  # noqa: BLE001 - keep the worker alive
            print(f"download worker: {e!r}", file=sys.stderr, flush=True)
            time.sleep(30)


if __name__ == "__main__":
    main()
