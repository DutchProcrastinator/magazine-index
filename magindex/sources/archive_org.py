"""archive.org: search by magazine title; list the files of multi-issue items."""
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from . import BUNDLE_RE, Offer, parse_offer, region_of, title_rest

NAME = "archive.org"
PAUSE = 1.0          # seconds between requests
ROWS = 1000
MAX_PAGES = 5
LANGS = {"English": {"eng", "en", "english"}, "Dutch": {"dut", "nld", "nl", "dutch"}}
ISSUE_FILE_RE = re.compile(r"\.(?:pdf|cbz|cbr|cb7)$", re.I)
_last = 0.0


def _get(url: str):
    global _last
    for attempt in range(4):
        time.sleep(max(0, _last + PAUSE - time.time()))
        _last = time.time()
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504) or attempt == 3:
                raise
            time.sleep(int(e.headers.get("Retry-After") or 0) or 15 * (attempt + 1))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
            if attempt == 3:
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


def search(name: str, language: str | None) -> list[Offer]:
    out = []
    for page in range(1, MAX_PAGES + 1):
        args = [("q", query(name)), ("rows", ROWS), ("page", page), ("output", "json"), ("sort[]", "identifier asc")]
        args += [("fl[]", f) for f in ("identifier", "title", "date", "item_size", "language")]
        res = _get("https://archive.org/advancedsearch.php?" + urllib.parse.urlencode(args))["response"]
        for doc in res["docs"]:
            if not wrong_language(doc, language):
                out += offers_from(doc, name)
        if page * ROWS >= res["numFound"]:
            break
    return out
