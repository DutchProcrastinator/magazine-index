"""Free-text search across all sources, for any magazine (also ones the library doesn't have).

archive.org is a module, the other sites are `catalog.Site`s. Each has `find(words, years) -> (hits, total)`. Hits are grouped per magazine and
checked against the library. archive.org is searched in the local index (`index.py`) once that exists;
live results are cached in memory for a while.
"""
import re
import time
from dataclasses import asdict, dataclass

from ..parse import MONTH_ALT
from . import BUNDLE_RE, OTHER_REGION_RE, Offer, _squash, _status, archive_org, base_name, index, name_key, parse_offer, region_of, switched_off, title_rest

LANGUAGES = {"": "English + Dutch", "English": "English", "Dutch": "Dutch", "any": "Any language"}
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
PART_RE = re.compile(r"\b(?:table of contents|index)\s*$", re.I)   # microfilm leaflets, not issues


@dataclass
class Hit:
    source: str
    offer: Offer
    languages: list
    thumb: str | None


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
    return bool(BUNDLE_RE.search(offer.title)) or (offer.issue is None and offer.month is None)


def list_set(con, ident: str) -> dict:
    """The issue files inside an archive.org item, checked against the library."""
    title = index.title_of(ident) or ident
    lib, rows = _Library(con), []
    base = lib.match(title)
    region = region_of(title)
    year = YEAR_RE.search(title)
    for fname, size in index.files(ident):
        stem = fname.rsplit("/", 1)[-1].rsplit(".", 1)[0]
        name = base or magazine_name(title)
        issue, volume, y, month, kind = parse_offer(name, stem.replace("_", " "))
        o = Offer(ident, fname, stem, "", size, issue, volume, y or (int(year[1]) if year else None), month,
                  region_of(stem) or region)
        status = ("unsure" if kind else lib.status(base, o)) if base else "new"
        rows.append((o, status))
    return {"title": title, "rows": rows}


class _Library:
    """Matches titles to the series of the magazine libraries."""

    def __init__(self, con):
        self.con, self.bases, self.items = con, {}, {}
        for s in con.execute(
                "SELECT series.id, series.name FROM series JOIN library ON library.id=series.library_id"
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
                    "SELECT issue, volume, year, month FROM item WHERE series_id=? AND missing=0", (s["id"],)).fetchall()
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
    # The index only holds English, Dutch and unlabelled items.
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
    wanted = {"": {"English", "Dutch"}, "any": None}.get(language, {language})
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
        g["have"] = sum(st == "have" for _, st in g["rows"])
    return {"groups": out, "shown": sum(len(g["rows"]) for g in out), "capped": capped, "errors": errors,
            "index": indexed}


SOURCES = _sources()
