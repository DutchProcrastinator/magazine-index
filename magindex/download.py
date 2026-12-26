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
import struct
import sys
import time
import urllib.error
import zipfile
from collections import Counter
from dataclasses import asdict

from . import db, languages, meta, scan, sources
from .parse import MONTH_NAMES, day_of, parse_path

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
SHOW_FINISHED = "-1 day"   # how long finished, cancelled and deleted rows stay on /jobs; failed ones stay until retried or removed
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
        if o and source not in off and can_download(source):
            n += _add(con, source, o, series_id)
    con.commit()
    return n


def _same(a, b) -> bool:
    """Two copies of one issue."""
    if not (a["issue"] or a["month"]):
        return False
    return all(a[f] == b[f] for f in ("issue", "volume", "year", "month")) and (
        bool(a["issue"]) or day_of(a["title"]) == day_of(b["title"]))


def _add(con, source: str, o, series_id: int | None, name: str | None = None, language: str | None = None) -> bool:
    """Put one offer in the queue. False when it, or another copy of the same issue, is already on its way."""
    mine = con.execute("SELECT * FROM download WHERE series_id IS ? AND name IS ? AND language IS ? ORDER BY id DESC",
                       (series_id, name, language)).fetchall()

    def exact(d):
        return (d["source"], d["ident"], d["file"]) == (source, o["ident"], o["file"])
    if any(d["status"] in ("queued", "running") and (exact(d) or _same(o, d)) for d in mine):
        return False
    if old := next((d for d in mine if d["status"] in ("error", "cancelled") and exact(d)), None):
        return retry(con, old["id"])
    con.execute("INSERT INTO download (source, ident, file, title, url, series_id, name, language, issue, volume, year,"
                " month, region) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (source, o["ident"], o["file"], o["title"], o["url"], series_id, name, language, o["issue"], o["volume"],
                 o["year"], o["month"], o["region"]))
    return True


def enqueue_offers(con, picks, name: str, language: str) -> dict:
    """Queue what was picked while searching or browsing, to be filed under `name`: a series of the library or a new
    magazine. Of several copies of an issue only the best one is taken.
    Returns {'queued': n, 'skipped': [reasons], 'name': where it goes, 'new': bool}. ValueError for a bad name."""
    from .sources import find
    if language not in languages.enabled(con):
        raise ValueError("Choose one of these languages: " + ", ".join(languages.enabled(con)) + ".")
    series = find.target(con, name, language)
    # "!" marks the language folders; a year or "jaargang 3" would be read as a subfolder.
    clean = clean_name(name).lstrip("! ")
    if not series and (not re.search(r"\w", clean) or parse_path(f"! x/{clean}/x.pdf").series != clean):
        raise ValueError(f"“{name.strip()}” can’t be used as a folder name.")
    base, region = sources.base_name(series["name"]) if series else (clean, None)
    items = con.execute("SELECT title, issue, volume, year, month FROM item WHERE series_id=? AND missing=0"
                        " AND COALESCE(kind, 'regular')='regular'", (series["id"],)).fetchall() if series else []
    off, offers, skipped, sets = sources.switched_off(con), [], [], {}
    for source, ident, file in dict.fromkeys(map(tuple, picks)):
        try:
            if source in off or not can_download(source):
                raise LookupError(f"{source} has no downloads here")
            o = dict(asdict(find.offer_of(source, ident, file, base, sets)), source=source)
        except (LookupError, OSError) as e:   # URLError is an OSError
            skipped.append(f"{file or ident}: {str(e) or type(e).__name__}")
            continue
        status = sources._status(o, items, region, False)
        if status in ("have", "other"):
            skipped.append(f"{o['title']}: " + ("already in the library" if status == "have" else "another edition"))
        else:
            offers.append(o)
    queued = 0
    for o in offers:
        if any(o is not other and _same(o, other) and best_offer([o, other]) is other for other in offers):
            skipped.append(f"{o['title']}: another copy was taken")
        elif _add(con, o["source"], o, series and series["id"], None if series else clean, None if series else language):
            queued += 1
        else:
            skipped.append(f"{o['title']}: already queued")
    con.commit()
    return {"queued": queued, "skipped": skipped, "name": series["name"] if series else clean, "new": not series}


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


def states(con, series_id: int | None = None) -> dict:
    """{(source, ident, file): latest download row}, of one series or of all."""
    where, args = ("WHERE series_id=?", (series_id,)) if series_id else ("", ())
    return {(r["source"], r["ident"], r["file"]): r
            for r in con.execute(f"SELECT * FROM download {where} ORDER BY id", args)}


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


def takeable(con, series_id: int, missing=None, only=None) -> list:
    """The copies to download when everything a series lacks is wanted: the best one of each issue. Leaves out what is
    on its way, what was downloaded before (also when it couldn't be matched afterwards) and what was deleted.
    `missing`: from sources.compare(), if that was done already; `only`: just the issues with one of these offers."""
    if missing is None:
        missing = sources.compare(con, series_id)["missing"]
    if not missing:
        return []
    known = states(con, series_id)
    gone = con.execute("SELECT title, issue, volume, year, month FROM item WHERE series_id=? AND missing=1 AND ("
                       "id IN (SELECT item_id FROM deletion) OR id IN (SELECT item_id FROM item_language WHERE trashed=1))",
                       (series_id,)).fetchall()
    out = []
    for _, offers in missing:
        keys = [(o["source"], o["ident"], o["file"]) for o in offers]
        if only is not None and not any(k in only for k in keys):
            continue
        if any(k in known and known[k]["status"] in ("queued", "running", "done", "deleted") for k in keys):
            continue
        if gone and any(sources._status(o, gone, None, False, undated="have") == "have" for o in offers):
            continue
        if best := best_offer(offers):
            out.append(best)
    return out


def totals(offers) -> dict:
    """Of what takeable() returned: 'unknown' is the number of issues without a size."""
    return {"count": len(offers), "size": sum(o["size"] or 0 for o in offers), "unknown": sum(not o["size"] for o in offers)}


def cancel_queued(con) -> int:
    """Everything that hasn't started yet."""
    cur = con.execute("UPDATE download SET status='cancelled', finished_at=datetime('now') WHERE status='queued'")
    con.commit()
    return cur.rowcount


def _date(row) -> str:
    """The day only matters without an issue number: that is how weeklies are told apart."""
    day = day_of(row["title"]) if row["month"] and not row["issue"] else None
    return " ".join(str(x) for x in (day, MONTH_NAMES[row["month"] or 0], row["year"]) if x)


def label(row, series: str | None) -> str:
    date = _date(row)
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


def on_list(t: str) -> str:
    """SQL: whether a row of table alias `t` (download or job) is still shown on /jobs. Finished rows go off the
    list by themselves, failed ones only when removed by hand. All stay in the table: what was downloaded before is
    looked up there."""
    return (f"({t}.status!='removed' AND ({t}.status='error' OR {t}.finished_at IS NULL"
            f" OR {t}.finished_at > datetime('now', '{SHOW_FINISHED}')))")


def remove_failed(con, table: str, row_id: int | None = None) -> int:
    """Take one failed row of `download` or `job` off the list, or all of them."""
    if table not in ("download", "job"):
        raise ValueError(table)
    cur = con.execute(f"UPDATE {table} SET status='removed' WHERE status='error' AND (? IS NULL OR id=?)",
                      (row_id, row_id))
    con.commit()
    return cur.rowcount


def listing(con, limit=200) -> list[dict]:
    rows = con.execute(f"""
        SELECT d.*, COALESCE(s.name, d.name) AS series, i.id AS item_id, datetime(d.created_at, 'localtime') AS created_local,
               datetime(d.finished_at, 'localtime') AS finished_local
        FROM download d LEFT JOIN series s ON s.id=d.series_id
        LEFT JOIN item i ON i.relpath=d.relpath AND i.library_id=s.library_id AND i.missing=0
        WHERE {on_list('d')}
        ORDER BY d.status='running' DESC, d.status='queued' DESC, d.status='error' DESC,
                 CASE WHEN d.status='queued' THEN d.id END, d.finished_at DESC, d.id DESC LIMIT ?""", (limit,))
    return [dict(r, label=label(r, r["series"])) for r in rows]


def overview(con) -> dict:
    """Same shape as the job kinds in jobs.overview()."""
    running = [{"name": label(r, r["series"]), "url": r["url"], "bytes_done": r["bytes_done"], "size": r["size"],
                "seconds": r["seconds"]} for r in con.execute(
        "SELECT d.*, COALESCE(s.name, d.name) AS series, CAST(strftime('%s','now') - strftime('%s', d.started_at) AS INTEGER) AS seconds"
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
    date = _date(row)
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


def new_folder(root: str, name: str, language: str) -> str:
    """The folder for a magazine without one. A folder that differs only in case is used as it is."""
    top, name = f"! {language}", clean_name(name)
    try:
        there = os.listdir(os.path.join(root, top))
    except FileNotFoundError:   # an unmounted disk leaves an empty folder: don't fill the container's own disk
        # An added language gets its folder with the first download.
        if language in languages.BASE or not any(os.path.isdir(os.path.join(root, f"! {b}")) for b in languages.BASE):
            raise Failed(f"library folder not found: {top}")
        there = []
    return f"{top}/" + next((d for d in there if d.lower() == name.lower()), name)


def folder(con, series_id: int, year: int | None) -> str | None:
    """Where the series keeps its regular issues of that year, relative to the library root. None if it has no folder."""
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
        return None
    if same_year:
        return "/".join(same_year.most_common(1)[0][0])
    tops = Counter()
    for d, n in dirs.items():
        tops[d[:2]] += n
    top = tops.most_common(1)[0][0]
    by_year = sum(n for d, n in dirs.items() if len(d) > 2 and re.fullmatch(r"(?:18|19|20)\d\d", d[2]))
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
    size, failures, expected = remote["size"], 0, None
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
    check(part, remote, sized=bool(size or expected))


def has_end(part, ext: str) -> bool:
    """Whether the file has the end its format should have: a download that was cut off lacks it."""
    size = os.path.getsize(part)
    with open(part, "rb") as f:
        head = f.read(32)
        f.seek(max(0, size - 4096))
        tail = f.read()
    if head.startswith(b"PK"):
        return zipfile.is_zipfile(part)
    if head.startswith(b"7z"):    # the start header says where the end header is and how long
        return len(head) == 32 and size >= 32 + sum(struct.unpack("<QQ", head[12:28]))
    if head.startswith(b"Rar!"):  # the end-of-archive block, RAR 5 or older
        return b"\x1d\x77\x56\x51\x03\x05\x04\x00" in tail or b"\xc4\x3d\x7b\x00\x40\x07\x00" in tail
    return ext != "pdf" or b"%%EOF" in tail


def check(part, remote: dict, sized: bool = True):
    """`sized`: the length was checked already. Without a length or checksum the end of the file has to be there."""
    with open(part, "rb") as f:
        head = f.read(1024)
        f.seek(0)
        md5 = hashlib.file_digest(f, "md5").hexdigest() if remote["md5"] else None
    ext = remote["name"].rsplit(".", 1)[-1].lower()
    ok = b"%PDF" in head if ext == "pdf" else head.startswith(MAGIC[ext])
    if md5 != remote["md5"] or not ok:
        part.unlink()   # don't resume from a bad file
        raise Failed("the file is damaged (checksum differs)" if md5 != remote["md5"] else f"not a real {ext} file")
    if not sized and not md5 and not has_end(part, ext):
        part.unlink()
        raise Failed("the file seems to be cut off (the site doesn't say how long it should be)")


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


def run(con, row) -> tuple[str, int | None, dict]:
    """Download and file one row; returns its path relative to the library root, its item id
    (None when it isn't indexed yet) and the file it came from."""
    from .sources.find import target
    # A new magazine is an ordinary series once its first issue is in.
    series = con.execute("SELECT * FROM series WHERE id=?", (row["series_id"],)).fetchone() if row["series_id"] \
        else row["name"] and target(con, row["name"], row["language"])
    if not series and not row["name"]:
        raise Failed("the series is no longer in the library")
    name, language = (series["name"], series["language"]) if series else (row["name"], row["language"])
    lib = con.execute("SELECT * FROM library WHERE id=?", (series["library_id"],)).fetchone() if series else \
        con.execute("SELECT * FROM library WHERE kind='magazines' ORDER BY id").fetchone()
    base, region = sources.base_name(name)
    items = con.execute("SELECT title, issue, volume, year, month FROM item WHERE series_id=? AND missing=0"
                        " AND COALESCE(kind, 'regular')='regular'", (series["id"],)).fetchall() if series else []
    if sources._status(row, items, region, False) == "have":
        raise Failed("already in the library")
    row = dict(row, year=year_between(items, row))
    where = series and folder(con, series["id"], row["year"])
    if not where:
        where = new_folder(lib["root"], name, language or "English")
    elif not os.path.isdir(os.path.join(lib["root"], *where.split("/")[:2])):   # unmounted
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
    rel = f"{where}/{file_name(name, row, remote['name'])}"
    place(part, lib["root"], rel)
    con.execute("UPDATE download SET relpath=? WHERE id=?", (rel, row["id"]))
    con.commit()
    part.unlink()
    try:
        with open(os.path.join(lib["root"], LOG_NAME), "a", encoding="utf-8") as f:
            f.write(f"{row['url']}\t{os.path.join(lib['root'], rel)}\n")
    except OSError as e:
        print(f"couldn't write {LOG_NAME}: {e}", file=sys.stderr, flush=True)
    item_id = None
    try:
        item_id = register(con, lib, rel, row)
        con.execute("UPDATE download SET series_id=(SELECT series_id FROM item WHERE id=?) WHERE id=?",
                    (item_id, row["id"]))
        con.commit()
    except sqlite3.OperationalError as e:   # the file is in place: the hourly scan adds it
        print(f"not indexed yet ({e}): {rel}", file=sys.stderr, flush=True)
    return rel, item_id, remote


def take_text(con, row, item_id: int, remote: dict) -> None:
    """Take over the OCR text archive.org has for the file just filed. Whatever goes wrong here, the download is done;
    the nightly import (sources/ocr_text.py) tries again."""
    from .sources import archive_org, ocr_text
    if row["source"] != archive_org.NAME or quiet_until() or archive_org.NAME in sources.switched_off(con):
        return
    try:
        n = ocr_text.take_one(con, item_id, row["ident"], remote)
        print(f"[{row['id']}] text of {n} pages from archive.org", flush=True)
    except Exception as e:  # noqa: BLE001
        con.rollback()
        print(f"[{row['id']}] no text from archive.org: {e or repr(e)}", flush=True)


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
        rel, item_id, remote = run(con, row)
    except Stopped as e:
        print(f"[{row['id']}] stopped: {e}", flush=True)
        finish(con, row["id"], "queued")   # no effect on a cancelled one
    except Exception as e:  # noqa: BLE001 - shown on the Jobs page
        print(f"[{row['id']}] failed: {e!r}", file=sys.stderr, flush=True)
        finish(con, row["id"], "error", e if str(e) else repr(e))
    else:
        print(f"[{row['id']}] filed as {rel}", flush=True)
        finish(con, row["id"], "done")
        if item_id:
            take_text(con, row, item_id, remote)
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
