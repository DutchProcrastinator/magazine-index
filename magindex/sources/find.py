"""Free-text search across all sources, for any magazine (also ones the library doesn't have).

archive.org is a module, the other sites are `catalog.Site`s. Each has `find(words, years) -> (hits, total)`. Hits are grouped per magazine and
checked against the library. archive.org is searched in the local index (`index.py`) once that exists;
live results are cached in memory for a while.
"""
import re
import time
import urllib.parse
from collections import Counter
from dataclasses import asdict, dataclass, replace

from .. import languages
from ..parse import MONTH_ALT
from . import (BUNDLE_RE, OTHER_REGION_RE, Offer, _squash, _status, archive_org, base_name, index, name_key, names_other,
               parse_offer, region_of, switched_off, title_rest)

CACHE_SECONDS = 900
CACHE_MAX = 40
_cache = {}


def _sources():
    from .sites import SITES
    return {archive_org.NAME: archive_org, **SITES}

_MARK = (r"(?:issues?|iss|numbers?|nr|no|n°|vol|volume|v|jaargang(?:en)?)\b[\s.]*[#\d]|#\s*\d"
         r"|(?:" + MONTH_ALT + r")\b[\s,.'’\-]*\d|(?:18|19|20)\d\d(?!\d)")
# Where the magazine's name ends: an issue, volume or date marker, or a number that ends the title
# or is followed by one ("Amiga Byte 59", "BYTE 06 (1985)").
NAME_END_RE = re.compile(r"(?<=\S)[\s\-–—~:;,(\[|/.]+(?:the\s+)?(?:" + _MARK + r"|\d{1,4}[a-z]?\s*(?:$|[(\[\-–—:,]|" + _MARK + r"))",
                         re.I)
YEAR_RE = re.compile(r"(?<!\d)((?:18|19|20)\d\d)(?!\d)")
# "1935 to 1939 Popular Science", "Life 1950-1959": several years in one item.
SPAN = r"(?:18|19|20)\d\d\s*(?:[-–—]|to|through|t/m)\s*(?:18|19|20)\d\d(?!\d)"
SPAN_RE = re.compile(r"(?<!\d)" + SPAN, re.I)
LEAD_SPAN_RE = re.compile(r"^" + SPAN + r"[\s:.,\-–—]+(?=.*[^\W\d_]{2})", re.I)
PART_RE = re.compile(r"\b(?:table of contents|index)\s*$", re.I)   # microfilm leaflets, not issues


@dataclass
class Hit:
    source: str
    offer: Offer
    languages: list
    thumb: str | None


def language_options(con) -> dict[str, str]:
    """The choices of the language filter; "" stands for all wanted languages."""
    on = languages.enabled(con)
    return {"": " + ".join(on) if len(on) < 4 else "My languages", **{l: l for l in on}, "any": "Any language"}


def words_of(q: str) -> list[str]:
    return re.findall(r"\w+(?:['’]\w+)*", q)[:12]


def parse_years(text: str) -> tuple[int, int] | None:
    """'1985' or '1985-1990'; None when empty. ValueError for anything else."""
    text = text.strip()
    if not text:
        return None
    m = re.fullmatch(r"(\d{4})(?:\s*[-–]\s*(\d{4}))?", text)
    if not m:
        raise ValueError("Year must look like 1985 or 1985-1990.")
    a, b = int(m[1]), int(m[2] or m[1])
    if not 1800 <= min(a, b) <= max(a, b) <= 2100:
        raise ValueError("Year must be between 1800 and 2100.")
    return min(a, b), max(a, b)


def magazine_name(title: str) -> str:
    """'BYTE Vol 10-09 1985-09' -> 'BYTE'."""
    t = re.sub(r"\.(?:pdf|cb[rz7]|zip|rar)$", "", title.strip(), flags=re.I).replace("_", " ")
    if " " not in t:
        t = t.replace("-", " ")
    t = LEAD_SPAN_RE.sub("", t)
    m = NAME_END_RE.search(t)
    name = (t[:m.start()] if m else t).strip(" -–—~:;,([|/.")
    return re.sub(r"\s+", " ", name) or t


def enabled(con) -> list[str]:
    """Names of the sources that are switched on."""
    off = switched_off(con)
    return [n for n in SOURCES if n not in off]


def _search(source: str, words, years):
    if source != archive_org.NAME:   # searched locally, nothing to save
        return SOURCES[source].find(words, years)
    key, now = (source, tuple(w.lower() for w in words), years), time.time()
    hit = _cache.get(key)
    if hit and now - hit[0] < CACHE_SECONDS:
        return hit[1]
    res = SOURCES[source].find(words, years)
    while len(_cache) >= CACHE_MAX:
        _cache.pop(next(iter(_cache)), None)
    _cache[key] = (now, res)
    return res


def is_set(offer: Offer) -> bool:
    """Probably holds several issues, so worth listing its files."""
    return bool(BUNDLE_RE.search(offer.title) or SPAN_RE.search(offer.title)) or (offer.issue is None and offer.month is None)


def _set_offers(ident: str, title: str, name: str) -> list[tuple[Offer, str | None]]:
    """[(offer, kind)] for the issue files inside an archive.org item."""
    page = f"https://archive.org/details/{urllib.parse.quote(ident)}"
    region, year, files, out = region_of(title), YEAR_RE.search(title), index.files(ident), []
    for fname, size in files:
        # A lone file is the issue in the item's title, whatever the file is called.
        stem = title if len(files) == 1 else fname.rsplit("/", 1)[-1].rsplit(".", 1)[0]
        issue, volume, y, month, kind = parse_offer(name, stem.replace("_", " "))
        out.append((Offer(ident, fname, stem, page, size, issue, volume, y or (int(year[1]) if year else None), month,
                          region_of(stem) or region), kind))
    return out


def list_set(con, ident: str) -> dict:
    """The issue files inside an archive.org item, checked against the library. Status 'other': a file that seems to
    belong to another magazine."""
    title = title_of(ident) or ident
    lib, rows = _Library(con), []
    base = lib.match(title)
    name = base or magazine_name(title)
    offers = _set_offers(ident, title, name)
    for o, kind in offers:
        if len(offers) > 1 and names_other(o.file, name):
            status = "other"
        else:
            status = ("unsure" if kind else lib.status(base, o)) if base else "new"
        rows.append((o, status))
    if not rows:   # uploaded as page images: the site makes a PDF of those
        o = next((h.offer for h in _cached() if h.offer.ident == ident), None) or archive_hit(ident).offer
        rows.append((o, lib.status(base, o) if base else "new"))
    return {"title": title, "rows": rows, "series": [s for s, _ in lib.bases[base]] if base else [], "magazine": name}


def _cached() -> list:
    """Hits of recent live searches, which may be missing from the index."""
    return [h for _, (hits, _) in list(_cache.values()) for h in hits if h.source == archive_org.NAME]


def archive_hit(ident: str) -> Hit:
    """One archive.org item: from the index, a recent live search or the site itself. LookupError if it isn't there."""
    if doc := index.doc_of(ident):
        return archive_org.hit_from(doc)
    if hit := next((h for h in _cached() if h.offer.ident == ident), None):
        return hit
    return archive_org.hit_from(archive_org.doc_of(ident))


def title_of(ident: str) -> str | None:
    try:
        return archive_hit(ident).offer.title
    except LookupError:
        return None


def offer_of(source: str, ident: str, file: str, name: str, sets: dict | None = None) -> Offer:
    """What a pick on the pages stands for, to be filed as the magazine `name`. Specials and the like lose their number:
    it isn't a regular issue number. `sets` remembers the files of sets between calls. LookupError if it isn't listed (any more)."""
    if source != archive_org.NAME:
        if source not in SOURCES:
            raise LookupError(f"unknown source {source}")
        return SOURCES[source].offer_of(ident)
    o = archive_hit(ident).offer
    if file:
        sets = {} if sets is None else sets
        if ident not in sets:
            sets[ident] = {f.file: f for f, _ in _set_offers(ident, o.title, magazine_name(o.title))}
        o = sets[ident].get(file)
        if not o:
            raise LookupError("this file isn't in the set")
    kind = parse_offer(name, o.title.replace("_", " "))[4]
    return replace(o, issue=None, volume=None, month=None) if kind else o


def target(con, name: str, language: str):
    """The library's series with this name (preferably in this language), or None: then it is a new magazine."""
    rows = con.execute("SELECT series.* FROM series JOIN library ON library.id=series.library_id"
                       " WHERE library.kind='magazines'").fetchall()
    low, key = name.strip().lower(), name_key(name)
    found = [s for s in rows if s["name"].lower() == low] or [s for s in rows if key and name_key(s["name"]) == key]
    return min(found, key=lambda s: s["language"] != language, default=None)


def series_names(con) -> list[str]:
    return [r[0] for r in con.execute("SELECT DISTINCT series.name FROM series JOIN library ON library.id=series.library_id"
                                      " WHERE library.kind='magazines' ORDER BY series.name COLLATE NOCASE")]


def file_as(name: str, series, languages) -> dict:
    """Suggested name and language for filing: the library's own name, or none when it has several editions."""
    if series:
        return {"name": series[0]["name"] if len(series) == 1 else "", "language": series[0]["language"]}
    n = Counter(l for l in languages if l in archive_org.LANGS).most_common(1)
    return {"name": name, "language": n[0][0] if n else "English"}


class _Library:
    """Matches titles to the series of the magazine libraries."""

    def __init__(self, con):
        self.con, self.bases, self.items = con, {}, {}
        for s in con.execute(
                "SELECT series.id, series.name, series.language FROM series JOIN library ON library.id=series.library_id"
                " WHERE library.kind='magazines' AND EXISTS"
                " (SELECT 1 FROM item WHERE series_id=series.id AND missing=0)"):
            base, region = base_name(s["name"])
            self.bases.setdefault(base, []).append((s, region))
        self.keys = {k: b for b in self.bases if (k := name_key(b))}
        self.prefixes = sorted(((re.sub(r"^the ", "", _squash(b).lower()), b) for b in self.bases),
                               key=lambda p: -len(p[0]))

    def match(self, title: str) -> str | None:
        t = re.sub(r"^the ", "", _squash(title).lower())
        found = next((b for p, b in self.prefixes if t.startswith(p) and title_rest(title, b) is not None), None)
        # Written differently: "PC World" for PCWorld, "Tips Tricks" for Tips & Tricks.
        return found or (self.keys.get(name_key(magazine_name(title))) if not OTHER_REGION_RE.search(title) else None)

    def status(self, base: str, offer: Offer) -> str:
        series, o, found = self.bases[base], asdict(offer), set()
        for s, region in series:
            if s["id"] not in self.items:
                self.items[s["id"]] = self.con.execute(
                    "SELECT title, issue, volume, year, month FROM item WHERE series_id=? AND missing=0", (s["id"],)).fetchall()
            found.add(_status(o, self.items[s["id"]], region, len(series) > 1))
        found.discard("other")
        if not found:
            return "missing"
        return found.pop() if len(found) == 1 else "unsure"   # US and UK editions disagree


def library_names(con) -> dict[str, str]:
    """{name_key: name} of the magazines in the library."""
    return _Library(con).keys


def check(con, hits) -> tuple[list, list]:
    """([(hit, status)], library series they belong to)."""
    lib, rows, series = _Library(con), [], {}
    for h in hits:
        base = lib.match(h.offer.title)
        rows.append((h, lib.status(base, h.offer) if base else "new"))
        if base:
            series.update((s["id"], s) for s, _ in lib.bases[base])
    return rows, list(series.values())


def _order(hit: Hit):
    o = hit.offer
    n = re.match(r"\d+", o.issue or "")
    return (o.year is None, o.year or 0, o.month or 0, o.volume or 0, int(n[0]) if n else 0, o.title.lower())


def find(con, q: str, source: str = "", language: str = "", years=None, hide_have: bool = False,
         live: bool = False) -> dict:
    """{'groups': [...], 'shown': n, 'capped': [(source, fetched, total)], 'errors': [(source, message)],
    'index': index status if it was used}"""
    words, hits, capped, errors = words_of(q), [], [], []
    # The index only holds the wanted languages and unlabelled items.
    indexed = None if live or language == "any" else index.status()
    names = enabled(con)
    if archive_org.NAME not in names:
        indexed = None
    for name in [n for n in names if source not in SOURCES or n == source] if words else []:
        try:
            if indexed and name == archive_org.NAME:
                found, total = index.find(words, years, language)
            else:
                found, total = _search(name, words, years)
        except Exception as e:   # one source being down shouldn't hide the others
            errors.append((name, str(e) or type(e).__name__))
            continue
        hits += found
        if total > len(found):
            capped.append((name, len(found), total))
    wanted = {"": set(languages.enabled(con)), "any": None}.get(language, {language})
    lib, groups = _Library(con), {}
    for h in hits:
        o = h.offer
        if wanted and h.languages and not wanted & set(h.languages):
            continue
        if years and o.year and not years[0] <= o.year <= years[1]:
            continue
        if PART_RE.search(o.title):
            continue
        base = lib.match(o.title)
        status = lib.status(base, o) if base else "new"
        if hide_have and status == "have":
            continue
        name = base or magazine_name(o.title)
        g = groups.setdefault((bool(base), name_key(name)), {
            "name": name, "series": [s for s, _ in lib.bases[base]] if base else [], "rows": []})
        g["rows"].append((h, status))
    exact = name_key(" ".join(words))
    out = sorted(groups.values(), key=lambda g: (name_key(g["name"]) != exact, -len(g["rows"]), g["name"].lower()))
    for g in out:
        g["rows"].sort(key=lambda r: _order(r[0]))
        ys = [h.offer.year for h, _ in g["rows"] if h.offer.year]
        g["years"] = (min(ys), max(ys)) if ys else None
        g["file_as"] = file_as(g["name"], g["series"], [l for h, _ in g["rows"] for l in h.languages])
        g["have"] = sum(st == "have" for _, st in g["rows"])
    return {"groups": out, "shown": sum(len(g["rows"]) for g in out), "capped": capped, "errors": errors,
            "index": indexed}


SOURCES = _sources()
