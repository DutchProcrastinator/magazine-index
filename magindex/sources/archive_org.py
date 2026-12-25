"""archive.org: search by magazine title; list the files of multi-issue items."""
import contextlib
import datetime as dt
import fcntl
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from .. import db, languages
from . import BUNDLE_RE, Offer, parse_offer, region_of, title_rest

NAME = "archive.org"
PAUSE = 1.0          # seconds between requests
ROWS = 1000
MAX_PAGES = 5
LANGS = languages.CODES
ISSUE_FILE_RE = re.compile(r"\.(?:pdf|cbz|cbr|cb7)$", re.I)
FIND_ROWS = 2000
_patience = threading.local()


@contextlib.contextmanager
def _turn():
    """One request at a time with a pause in between, also across processes (web app, weekly check, downloads)."""
    with open(db.DATA_DIR / "archive_org.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        wait = os.stat(lock.fileno()).st_mtime + PAUSE - time.time()
        time.sleep(min(max(0, wait), PAUSE))
        try:
            yield
        finally:
            os.utime(lock.fileno())


def _fetch(url: str, timeout: int):
    with _turn(), urllib.request.urlopen(url, timeout=timeout) as r:
        return json.load(r)


@contextlib.contextmanager
def hurry():
    """In this thread, give up on an answer sooner: someone is waiting for it."""
    _patience.limits = 2, 30
    try:
        yield
    finally:
        del _patience.limits


def _get(url: str, attempts: int | None = None, timeout: int | None = None):
    limits = getattr(_patience, "limits", (4, 60))
    attempts, timeout = attempts or limits[0], timeout or limits[1]
    for attempt in range(attempts):
        try:
            return _fetch(url, timeout)
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504) or attempt == attempts - 1:
                raise
            time.sleep(int(e.headers.get("Retry-After") or 0) or 15 * (attempt + 1))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
            if attempt == attempts - 1:
                raise
            time.sleep(10 * (attempt + 1))


def query(name: str) -> str:
    n = re.sub(r"[^\w\s'&]", " ", name).strip()
    q = f'title:"{n}"'
    if len(n.split()) == 1:   # "Mega", "EDGE": far too common outside the magazine collections
        q = f'(title:"{n} magazine" OR title:"{n} issue" OR (title:"{n}" AND collection:magazine_rack))'
    # Lending-library items can't be downloaded.
    return f"{q} AND mediatype:texts AND NOT access-restricted-item:true"


def wrong_language(doc, language) -> bool:
    langs = doc.get("language") or []
    langs = {str(l).lower() for l in ([langs] if isinstance(langs, str) else langs)}
    return bool(langs) and not langs & (LANGS.get(language, set()) | {"mul", "und", "zxx"})


def files(ident: str):
    """Issue files (name, size) uploaded to an item, one per issue (PDF preferred over CBZ/CBR copies)."""
    best = {}
    for f in _get(f"https://archive.org/metadata/{urllib.parse.quote(ident)}/files").get("result", []):
        name = f.get("name", "")
        if f.get("source") != "original" or not ISSUE_FILE_RE.search(name):
            continue
        stem = name.rsplit(".", 1)[0].lower()
        if stem not in best or name.lower().endswith(".pdf"):
            best[stem] = (name, int(f.get("size") or 0))
    return sorted(best.values())


def pick_file(ident: str, file: str, name: str, issue, volume, year, month) -> dict:
    """The file to download for an offer: {name, size, md5}. LookupError when there is no clear choice."""
    listed = _get(f"https://archive.org/metadata/{urllib.parse.quote(ident)}/files").get("result", [])
    listed = [f for f in listed if ISSUE_FILE_RE.search(f.get("name", "")) and str(f.get("private")) != "true"]
    if file:
        found = [f for f in listed if f["name"] == file]
    else:
        best = {}
        for f in listed:   # like files(): the uploaded PDF wins over a CBZ/CBR copy
            stem = f["name"].rsplit(".", 1)[0].lower()
            if f.get("source") == "original" and (stem not in best or f["name"].lower().endswith(".pdf")):
                best[stem] = f
        found = list(best.values())
        if len(found) > 1:
            def same(f):
                i, v, y, m, _ = parse_offer(name, f["name"].rsplit("/", 1)[-1].replace("_", " "))
                if issue and i:
                    return i.lstrip("0") == issue.lstrip("0") and (not volume or not v or v == volume)
                return bool(year and month) and (y, m) == (year, month)
            matching = [f for f in found if same(f)]
            if len(matching) != 1:
                raise LookupError(f"holds {len(found)} files and it isn't clear which one is this issue")
            found = matching
        if not found:   # uploaded as page images: the site makes a PDF of those
            found = [f for f in listed if f["name"].lower().endswith(".pdf")
                     and not re.search(r"_(?:text|bw)\.pdf$", f["name"], re.I)]
    if len(found) != 1:
        raise LookupError("no downloadable PDF, CBZ or CBR at archive.org")
    f = found[0]
    return {"name": f["name"], "size": int(f.get("size") or 0) or None, "md5": f.get("md5")}


def open_file(ident: str, file: str, offset: int = 0, timeout: int = 60):
    """Open response for a file, from byte `offset`. Only opening it takes a turn, so searches aren't held up."""
    req = urllib.request.Request(f"https://archive.org/download/{urllib.parse.quote(ident)}/{urllib.parse.quote(file)}")
    if offset:
        req.add_header("Range", f"bytes={offset}-")
    with _turn():
        return urllib.request.urlopen(req, timeout=timeout)


def offers_from(doc, name: str, list_files=files) -> list[Offer]:
    title = doc.get("title") or ""
    title = title[0] if isinstance(title, list) else title
    rest = title_rest(title, name)
    if rest is None:
        return []
    ident, page = doc["identifier"], f"https://archive.org/details/{urllib.parse.quote(doc['identifier'])}"
    region = region_of(title)
    issue, volume, year, month, kind = parse_offer(name, title)
    if BUNDLE_RE.search(rest) or (issue is None and month is None):
        found = list_files(ident)
        if len(found) > 1:
            out = []
            for fname, size in found:
                stem = fname.rsplit("/", 1)[-1]
                i, v, y, m, k = parse_offer(name, stem.replace("_", " "))
                if k is None:
                    out.append(Offer(ident, fname, stem, page, size, i, v, y or year, m, region_of(stem) or region))
            return out
    if kind is not None:   # specials and the like carry no regular number
        return []
    if issue is None and year is None:
        d = re.match(r"(\d{4})-(\d\d)-01", str(doc.get("date") or ""))
        if d and d.group(2) != "01":   # January 1st usually only means "that year"
            year, month = int(d.group(1)), int(d.group(2))
    return [Offer(ident, "", title, page, int(doc.get("item_size") or 0) or None, issue, volume, year, month, region)]


def changed_at(doc) -> float:
    """When an item last changed (0 if unknown): a set may have got more issues since its files were listed."""
    dates = doc.get("oai_updatedate") or []
    try:
        return max(dt.datetime.fromisoformat(d).timestamp() for d in ([dates] if isinstance(dates, str) else dates))
    except ValueError:
        return 0


def search(name: str, language: str | None) -> list[Offer]:
    """Asks the site, not the local index: 8% of what this finds is outside the indexed collection."""
    from . import index
    out = []
    for page in range(1, MAX_PAGES + 1):
        args = [("q", query(name)), ("rows", ROWS), ("page", page), ("output", "json"), ("sort[]", "identifier asc")]
        args += [("fl[]", f) for f in ("identifier", "title", "date", "item_size", "language", "oai_updatedate")]
        res = _get("https://archive.org/advancedsearch.php?" + urllib.parse.urlencode(args))["response"]
        for doc in res["docs"]:
            if not wrong_language(doc, language):
                out += offers_from(doc, name, lambda ident, at=changed_at(doc): index.files(ident, at))
        if page * ROWS >= res["numFound"]:
            break
    return out


def doc_of(ident: str) -> dict:
    """One item, asked from the site. LookupError if it doesn't exist."""
    res = _get(f"https://archive.org/metadata/{urllib.parse.quote(ident)}", attempts=2, timeout=30)
    if not res.get("metadata"):
        raise LookupError(f"not at {NAME}")
    return dict(res["metadata"], identifier=ident, item_size=res.get("item_size"))


def _languages(doc) -> list[str]:
    """['English'] for 'eng'; other languages stay as they are, unknown ones are left out."""
    langs = doc.get("language") or []
    langs = [str(l).lower() for l in ([langs] if isinstance(langs, str) else langs)]
    return [next((n for n, codes in LANGS.items() if l in codes), l) for l in langs if l not in ("mul", "und", "zxx")]


def find_query(words, years=None) -> str:
    """Magazines with all words in the title, on any subject."""
    q = [f'title:"{w}"' for w in words]
    q.append("(collection:(magazine_rack OR periodicals) OR subject:magazine OR title:magazine)")
    if years:   # many items have no date, only a year in the title
        a, b = years
        q.append(f"(date:[{a}-01-01 TO {b}-12-31] OR title:({' OR '.join(map(str, range(a, b + 1)))}))")
    return " AND ".join(q) + " AND mediatype:texts AND NOT access-restricted-item:true"


def hit_from(doc):
    from .find import YEAR_RE, Hit, magazine_name
    title = doc.get("title") or doc["identifier"]
    title = str(title[0] if isinstance(title, list) else title)
    ident = urllib.parse.quote(doc["identifier"])
    issue, volume, year, month, _ = parse_offer(magazine_name(title), title.replace("_", " "))
    if year is None:
        in_title = YEAR_RE.search(title)
        date = re.match(r"(\d{4})(?:-(\d\d)-(\d\d))?", str(doc.get("date") or ""))
        if in_title:
            year = int(in_title[1])
        elif date:
            year = int(date[1])
            if month is None and date[2] and date[2] != "01":   # January 1st usually only means "that year"
                month = int(date[2])
    offer = Offer(doc["identifier"], "", title, f"https://archive.org/details/{ident}",
                  int(doc.get("item_size") or 0) or None, issue, volume, year, month, region_of(title))
    return Hit(NAME, offer, _languages(doc), f"https://archive.org/services/img/{ident}")


def find(words, years=None):
    """(hits, total found). Someone is waiting for this, so it gives up sooner than the weekly check."""
    args = [("q", find_query(words, years)), ("rows", FIND_ROWS), ("output", "json"), ("sort[]", "downloads desc")]
    args += [("fl[]", f) for f in ("identifier", "title", "date", "item_size", "language")]
    res = _get("https://archive.org/advancedsearch.php?" + urllib.parse.urlencode(args), attempts=2, timeout=30)
    if "response" not in res:
        raise RuntimeError("archive.org couldn't handle this search")
    return [hit_from(d) for d in res["response"]["docs"]], res["response"]["numFound"]
