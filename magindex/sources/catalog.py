"""Sites that simply publish files on web pages: their listing is read now and then into a local
catalogue (`sources.sqlite`, table `web_offer`), and searches only use that.

A `Site` has the same functions as the archive_org module (`find`, `search`, `pick_file`, `open_file`);
the sites themselves are in `sites.py`. robots.txt is respected, also its crawl delay.
CLI: python -m magindex.sources.catalog [--site NAME ...] [--force]
  Reads the sites whose listing is older than their `days`, then looks up missing issues in them.
"""
import argparse
import contextlib
import fcntl
import html
import http.client
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from .. import db
from ..parse import MONTH_ALT, MONTH_NAMES, MONTHS
from . import Offer, index, name_key, region_of, title_rest

AGENT = "Mozilla/5.0 (compatible; library-catalog/1.0)"
MAX_PAGE = 20 * 2**20
MAX_PAUSE = 30.0
PROGRESS_SECONDS = 300
SHRINK = 0.6            # a listing that lost more than 40% is probably a broken read: keep the old one
FIND_ROWS = 2000
FILE_RE = re.compile(r"\.(?:pdf|cbz|cbr|cb7)$", re.I)
SCHEMA = """
CREATE TABLE IF NOT EXISTS web_offer (
    id INTEGER PRIMARY KEY,
    source TEXT NOT NULL,
    ident TEXT NOT NULL,             -- path at the site
    name TEXT NOT NULL,              -- the magazine
    key TEXT NOT NULL,               -- name_key(name)
    title TEXT NOT NULL,
    issue TEXT, volume INTEGER, year INTEGER, month INTEGER,
    language TEXT,
    UNIQUE (source, ident)
);
CREATE INDEX IF NOT EXISTS web_offer_key ON web_offer(source, key);
CREATE VIRTUAL TABLE IF NOT EXISTS web_offer_fts USING fts5(title, content='web_offer', content_rowid='id');
CREATE TRIGGER IF NOT EXISTS web_offer_ai AFTER INSERT ON web_offer BEGIN
    INSERT INTO web_offer_fts(rowid, title) VALUES (new.id, new.title);
END;
CREATE TRIGGER IF NOT EXISTS web_offer_ad AFTER DELETE ON web_offer BEGIN
    INSERT INTO web_offer_fts(web_offer_fts, rowid, title) VALUES ('delete', old.id, old.title);
END;
"""


def connect():
    con = index.connect()
    con.executescript(SCHEMA)
    return con


# ---------- reading names and dates ----------

_YEAR = r"(?:18[5-9]\d|19\d\d|20[0-4]\d)"
_YMD_RE = re.compile(rf"(?<!\d)({_YEAR})(?:[-_. ]?)(0[1-9]|1[0-2])(?:[-_. ]?(0[1-9]|[12]\d|3[01]))?(?!\d)")
_MONTH_YEAR_RE = re.compile(rf"(?<![a-z])({MONTH_ALT})(?![a-z])\.?(?:[\s\-/&]*(?:{MONTH_ALT})(?![a-z])\.?)*"
                            rf"[\s\-,]*(?:(\d{{1,2}})(?:st|nd|rd|th)?[\s\-,]+)?({_YEAR})(?!\d)", re.I)
_YEAR_RE = re.compile(rf"(?<!\d)({_YEAR})(?!\d)")
_VOL_NO_RE = re.compile(r"(?<![a-z])(?:v|vol|volume)[\s.\-]*(\d{1,3}|[ivxl]+)[\s\-,.]*(?:n|no|nr|num|number|issue|iss|(?<=[\s\-])(?=\d))"
                        r"[\s.\-]*(\d{1,3})(?!\d)", re.I)
_VOL_RE = re.compile(r"(?<![a-z])(?:v|vol|volume)[\s.\-]*(\d{1,3})(?!\d)", re.I)
_ISSUE_RE = re.compile(r"(?:(?<![a-z])(?:issue|iss|no|nr|number)[\s.\-#]*|#\s*)(\d{1,4})(?!\d)", re.I)
_WHOLE_RE = re.compile(r"(?<![a-z])issue[\s.\-#]*(\d{1,4})(?!\d)", re.I)
_BARE_RE = re.compile(r"(?<=\s)(\d{1,4})\s*(?=\()")


def _number(s: str) -> int:
    if s.isdigit():
        return int(s)
    n = [{"i": 1, "v": 5, "x": 10, "l": 50}[c] for c in s.lower()]
    return sum(-a if a < b else a for a, b in zip(n, n[1:] + [0]))


@dataclass
class Read:
    issue: str | None = None
    volume: int | None = None
    year: int | None = None
    month: int | None = None
    day: int | None = None
    start: int = 0      # where the first of these begins: the name is before it


def read(text: str) -> Read:
    """Number and date from a file name such as 'Electronics_V42_N25_19691208'."""
    t, r, starts = text.replace("_", " "), Read(), []

    def cut(m):   # so that one number isn't read twice
        nonlocal t
        starts.append(m.start())
        t = t[:m.start()] + "\x00" * (m.end() - m.start()) + t[m.end():]
    if m := _VOL_NO_RE.search(t):
        r.volume, r.issue = _number(m[1]), str(int(m[2]))
        cut(m)
        if m := _WHOLE_RE.search(t):   # "Issue 38 Vol 4 No 8": the overall number says more
            r.volume, r.issue = None, str(int(m[1]))
            cut(m)
    if m := _YMD_RE.search(t):
        r.year, r.month, r.day = int(m[1]), int(m[2]), int(m[3]) if m[3] else None
        cut(m)
    elif m := _MONTH_YEAR_RE.search(t):
        r.year, r.month, r.day = int(m[3]), MONTHS[m[1].lower()], int(m[2]) if m[2] else None
        cut(m)
    if r.issue is None:
        if m := _ISSUE_RE.search(t) or _BARE_RE.search(t):
            if not _YEAR_RE.fullmatch(m[1]):
                r.issue = str(int(m[1]))
                cut(m)
        if m := _VOL_RE.search(t):
            r.volume = int(m[1])
            cut(m)
    if r.year is None and (m := _YEAR_RE.search(t)):
        r.year = int(m[1])
        cut(m)
    r.start = min(starts, default=len(t))
    return r


def pretty(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[_\-]+", " ", s)).strip(" .,(")


@dataclass
class Entry:
    ident: str
    name: str
    read: Read
    language: str | None = "English"

    @property
    def title(self) -> str:
        r = self.read
        num = (f" Vol. {r.volume}" if r.volume else "") + (f" No. {r.issue}" if r.volume and r.issue
                                                          else f" Issue {r.issue}" if r.issue else "")
        date = " ".join(str(x) for x in (r.day, MONTH_NAMES[r.month or 0], r.year) if x)
        return self.name + num + (f" ({date})" if date else "")

    @property
    def usable(self) -> bool:
        """Something to recognise the issue by."""
        return bool(self.name and (self.read.issue or self.read.month))


# ---------- fetching ----------

class Robots:
    """The rules for everybody (`User-agent: *`), from all groups that name it; the longest match wins."""

    def __init__(self, text: str):
        self.rules, self.delay, agents, open_group = [], 0.0, [], False
        for line in text.splitlines():
            k, _, v = line.split("#", 1)[0].partition(":")
            k, v = k.strip().lower(), v.strip()
            if k == "user-agent":
                agents = agents + [v] if open_group else [v]
                open_group = True
            elif k:
                open_group = False
                if "*" not in agents:
                    continue
                if k in ("allow", "disallow") and v:
                    v = urllib.parse.unquote(v)
                    rx = "".join(".*" if c == "*" else re.escape(c) for c in v.rstrip("$"))
                    self.rules.append((len(v), k == "allow", re.compile(rx + ("$" if v.endswith("$") else ""))))
                elif k == "crawl-delay":
                    with contextlib.suppress(ValueError):
                        self.delay = max(self.delay, float(v))

    def allows(self, path: str) -> bool:
        hits = [(n, ok) for n, ok, rx in self.rules if rx.match(path)]
        return max(hits)[1] if hits else True


class Page:
    def __init__(self, path: str, text: str):
        self.path, self.text = path, text

    def links(self):
        """(absolute url, link text) of every link."""
        for m in re.finditer(r"<a\b[^>]*?href\s*=\s*(?:\"([^\"]*)\"|'([^']*)')[^>]*>(.*?)(?=</a>|<a\b)", self.text,
                             re.S | re.I):
            text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]*>", " ", m[3]))).strip()
            yield html.unescape(m[1] or m[2] or "").strip(), text


@dataclass
class Site:
    NAME: str
    base: str                    # https://host
    crawl: object                # function(site) -> iterable of Entry
    pause: float = 1.5           # seconds between requests
    days: int = 30               # how long a listing stays good
    downloads: bool = True       # False: only shows what is there (e.g. members-only downloads)
    genre: str | None = None     # for the browser (browse.GENRES), when archive.org doesn't know the magazine
    note: str = ""
    files: str = ""              # address in front of the files, when they aren't on the site's own host
    query_files: bool = False    # files are at 'path?query' instead of at a plain path
    _robots: Robots | None = field(default=None, repr=False)
    _pages: int = field(default=0, repr=False)

    # --- requests

    @contextlib.contextmanager
    def _turn(self):
        """One request at a time with a pause in between, also across processes."""
        with open(db.DATA_DIR / f"{self.NAME}.lock", "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            pause = max(self.pause, self._robots.delay if self._robots else 0)
            time.sleep(min(max(0, os.stat(lock.fileno()).st_mtime + pause - time.time()), pause))
            try:
                yield
            finally:
                os.utime(lock.fileno())

    def url(self, path: str) -> str:
        return f"{self.base}/{urllib.parse.quote(path, safe='/()!,;+&@=~')}"

    def file_url(self, ident: str) -> str:
        path, _, query = ident.partition("?")
        if self.query_files and query:
            return f"{self.url(path)}?{urllib.parse.quote(query, safe=':=&')}"
        return f"{self.files}/{urllib.parse.quote(ident, safe='/()!,;+&@=~')}" if self.files else self.url(ident)

    def _open(self, url: str, timeout: int = 60, method: str = "GET", headers=None):
        req = urllib.request.Request(url, headers={"User-Agent": AGENT, **(headers or {})}, method=method)
        with self._turn():
            return urllib.request.urlopen(req, timeout=timeout)

    def _retry(self, do, attempts: int = 4):
        for attempt in range(attempts):
            try:
                return do()
            except urllib.error.HTTPError as e:
                if e.code not in (429, 500, 502, 503, 504) or attempt == attempts - 1:
                    raise
                after = e.headers.get("Retry-After") or ""
                if e.code == 429:   # too fast for this site: go slower from now on
                    self.pause = min(self.pause * 2, MAX_PAUSE)
                    print(f"{self.NAME}: asked to slow down, now {self.pause:g}s between requests", flush=True)
                time.sleep(min(int(after), 600) if after.isdigit() else (60 if e.code == 429 else 15) * (attempt + 1))
            except (OSError, http.client.HTTPException):
                if attempt == attempts - 1:
                    raise
                time.sleep(5 * (attempt + 1))

    @property
    def robots(self) -> Robots:
        if self._robots is None:
            def load():
                with self._open(f"{self.base}/robots.txt", 30) as r:
                    return r.read(2**20).decode("utf-8", "replace")
            try:
                self._robots = Robots(self._retry(load))
            except urllib.error.HTTPError as e:
                if e.code not in (404, 410):   # refused or broken: don't guess
                    raise
                self._robots = Robots("")
        return self._robots

    def path_of(self, href: str, page: str = "") -> str | None:
        """Path (unquoted, without leading slash) of a link on a page of this site; None for other sites."""
        u = urllib.parse.urlsplit(urllib.parse.urljoin(self.url(page), href))
        host = urllib.parse.urlsplit(self.base).netloc
        if u.scheme not in ("http", "https") or u.netloc.lower().removeprefix("www.") != host.removeprefix("www."):
            return None
        return urllib.parse.unquote(u.path).lstrip("/")

    def get(self, path: str, query: str = "") -> Page:
        if not self.robots.allows("/" + path):
            raise PermissionError(f"robots.txt doesn't allow /{path}")

        def load():
            with self._open(self.url(path) + (f"?{query}" if query else "")) as r:
                return r.read(MAX_PAGE).decode("utf-8", "replace")
        page = Page(path, self._retry(load))
        self._pages += 1
        return page

    # --- the listing

    def refresh(self) -> int:
        """Read the site's listing and replace the stored one."""
        found, shown = {}, time.monotonic()
        for e in self.crawl(self):
            if time.monotonic() - shown > PROGRESS_SECONDS:   # a big site takes hours
                shown = time.monotonic()
                print(f"{self.NAME}: {self._pages} pages read, {len(found)} issues so far", flush=True)
            if e.usable and self.robots.allows("/" + e.ident):
                found.setdefault(e.ident, e)
        con = connect()
        try:
            old = con.execute("SELECT COUNT(*) FROM web_offer WHERE source=?", (self.NAME,)).fetchone()[0]
            if not found or len(found) < old * SHRINK:
                raise RuntimeError(f"found only {len(found)} issues (had {old}): keeping the old listing")
            with con:
                con.execute("DELETE FROM web_offer WHERE source=?", (self.NAME,))
                con.executemany(
                    "INSERT INTO web_offer (source, ident, name, key, title, issue, volume, year, month, language)"
                    " VALUES (?,?,?,?,?,?,?,?,?,?)",
                    [(self.NAME, e.ident, e.name, name_key(e.name), e.title, e.read.issue, e.read.volume, e.read.year,
                      e.read.month, e.language) for e in found.values()])
                index.set_state(con, **{f"web:{self.NAME}": time.time()})
        finally:
            con.close()
        return len(found)

    def read_at(self) -> float | None:
        con = connect()
        try:
            return index.get_state(con, f"web:{self.NAME}")
        finally:
            con.close()

    # --- the same functions as archive_org

    def _offer(self, r) -> Offer:
        return Offer(r["ident"], "", r["title"], self.file_url(r["ident"]), None, r["issue"], r["volume"], r["year"],
                     r["month"], region_of(r["title"]))

    def offer_of(self, ident: str) -> Offer:
        con = connect()
        try:
            r = con.execute("SELECT * FROM web_offer WHERE source=? AND ident=?", (self.NAME, ident)).fetchone()
        finally:
            con.close()
        if not r:
            raise LookupError(f"no longer listed at {self.NAME}")
        return self._offer(r)

    def search(self, name: str, language: str | None) -> list[Offer]:
        key = name_key(name)
        con = connect()
        try:
            # The words of the name narrow it down (big sites list 80,000 issues); title_rest decides.
            rows = con.execute(
                "SELECT * FROM web_offer WHERE source=? AND (language IS NULL OR language=?) AND (key=? OR id IN"
                " (SELECT rowid FROM web_offer_fts WHERE web_offer_fts MATCH ?)) ORDER BY id",
                (self.NAME, language, key, '"' + re.sub(r"^the ", "", name, flags=re.I).replace('"', " ") + '"')).fetchall()
        finally:
            con.close()
        return [self._offer(r) for r in rows if r["key"] == key or title_rest(r["title"], name) is not None]

    def find(self, words, years=None):
        from .find import Hit
        where, args = ["web_offer_fts MATCH ?", "source=?"], [
            " ".join('"' + w.replace('"', "") + '"' for w in words), self.NAME]
        if years:
            where.append("year BETWEEN ? AND ?")
            args += years
        # CROSS JOIN: start from the words. Otherwise SQLite goes through all issues of the site (3 s for a big one).
        sql = f"FROM web_offer_fts CROSS JOIN web_offer ON web_offer.id=web_offer_fts.rowid WHERE {' AND '.join(where)}"
        con = connect()
        try:
            total = con.execute(f"SELECT COUNT(*) {sql}", args).fetchone()[0]
            rows = con.execute(f"SELECT web_offer.* {sql} ORDER BY year, month LIMIT ?", (*args, FIND_ROWS)).fetchall()
        finally:
            con.close()
        return [Hit(self.NAME, self._offer(r), [r["language"]] if r["language"] else [], None) for r in rows], total

    def _check(self, path: str):
        if not self.downloads:
            raise LookupError(f"{self.NAME} has no direct downloads: get this one on the site itself")
        if not self.robots.allows("/" + path):
            raise LookupError(f"{self.NAME} doesn't allow automatic downloads of this file")

    def pick_file(self, ident: str, file: str, name: str, issue, volume, year, month) -> dict:
        self._check(ident)

        def head():
            with self._open(self.file_url(ident), method="HEAD") as r:
                return r.headers.get("Content-Length")

        def first_byte():       # railwaypages.com sends you to a signed address that is only good for GET
            with self._open(self.file_url(ident), headers={"Range": "bytes=0-0"}) as r:
                total = (r.headers.get("Content-Range") or "").rpartition("/")[2]
                return total if total.isdigit() else None
        try:
            try:
                size = self._retry(head)
            except urllib.error.HTTPError as e:
                if e.code not in (403, 405):
                    raise
                size = self._retry(first_byte)
        except urllib.error.HTTPError as e:
            if e.code in (404, 410):
                raise LookupError(f"no longer at {self.NAME}")
            raise
        name = ident if FILE_RE.search(ident) else ident.rsplit("/", 1)[-1] + ".pdf"     # 'page?download=57:1946-01'
        return {"name": name, "size": int(size) if size else None, "md5": None}

    def open_file(self, ident: str, file: str, offset: int = 0, timeout: int = 60):
        self._check(ident)
        if self.query_files:
            offset = 0      # a download script: telecomerfgoed.nl answers 500 to a range, so start over
        return self._open(self.file_url(ident), timeout, headers={"Range": f"bytes={offset}-"} if offset else None)


# ---------- CLI ----------

def main():
    from . import browse, check_series, switched_off
    from .sites import SITES
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--site", nargs="*", choices=list(SITES), help="only these")
    ap.add_argument("--force", action="store_true", help="also when the listing is still fresh")
    a = ap.parse_args()
    connect().close()   # create the tables before the threads start
    lock, failed, done = threading.Lock(), [], []

    def one(site):
        at, t = site.read_at(), time.time()
        if at and not a.force and t - at < (site.days - 0.5) * 86400:
            print(f"{site.NAME}: still fresh", flush=True)
            return
        try:
            n = site.refresh()
        except Exception as e:  # noqa: BLE001 - one site shouldn't stop the others
            with lock:
                failed.append(site.NAME)
            print(f"{site.NAME}: failed: {e!r}", flush=True)
        else:
            with lock:
                done.append(site)
            print(f"{site.NAME}: {n} issues ({time.time() - t:.0f}s)", flush=True)
    db.init()
    off = switched_off(db.connect())
    sites = [s for n, s in SITES.items() if (n in a.site if a.site else n not in off)]
    if not sites:
        print("all sites are switched off", flush=True)
        return
    with ThreadPoolExecutor(len(sites)) as pool:   # different sites, so each still gets one request at a time
        list(pool.map(one, sites))
    if done:
        browse.rebuild()
        check_series(db.connect(), done)
    if failed:
        raise SystemExit(f"failed: {', '.join(failed)}")


if __name__ == "__main__":
    main()
