"""Browse everything the sources list: genre -> magazine -> issues.

Works on the stored listings only (`sources.sqlite`: archive.org's index and the smaller sites), never asks a site.
Titles are grouped per magazine ahead of time into the `browse_*` tables, because that takes several seconds;
`ensure()` redoes it in the background when a listing has changed. Which sources are switched on is applied
when a page is shown, so switching one off needs no rebuild.
CLI: python -m magindex.sources.browse   (rebuild now)
"""
import collections
import json
import re
import threading
import time
import unicodedata

from ..parse import MONTH_ALT
from . import archive_org, catalog, index, name_key

VERSION = 3             # raise it when the grouping or the genres change
FEW = 3                 # magazines with fewer issues than this are hidden unless asked for
PER_PAGE = 120
ISSUES = 300            # up to here all issues are on one page, above it one year at a time
SCHEMA = """
CREATE TABLE IF NOT EXISTS browse_mag (
    id INTEGER PRIMARY KEY,
    key TEXT NOT NULL UNIQUE,        -- name_key(name)
    name TEXT NOT NULL,
    genre TEXT NOT NULL,
    language TEXT                    -- if most labelled issues say so
);
CREATE INDEX IF NOT EXISTS browse_mag_genre ON browse_mag(genre);
CREATE TABLE IF NOT EXISTS browse_count (
    mag_id INTEGER NOT NULL,
    source TEXT NOT NULL,
    n INTEGER NOT NULL,
    y0 INTEGER, y1 INTEGER,
    views INTEGER NOT NULL,
    cover TEXT,                      -- most viewed issue
    PRIMARY KEY (mag_id, source)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS browse_item (
    mag_id INTEGER NOT NULL,
    source TEXT NOT NULL,
    ident TEXT NOT NULL,
    PRIMARY KEY (mag_id, source, ident)
) WITHOUT ROWID;
"""
OTHER, LETTERS, ADULT = "Other", "Newsletters", "Adult"
# Genre -> archive.org collections. An issue in several goes to the first genre here; "newsletters" says the least.
GENRES = {
    "Video games": "videogamemagazines game-newsletters",
    "Computers": "computermagazines",
    "Computer clubs & newsletters": "computernewsletters coleco-adam-newsletters",
    "Adult": "adultgamemagazines mensmagazines mensmagazines_post70s deemphasize",
    "Comics, anime & manga": "animemangamagazines",
    "Pulp & science fiction": "pulpmagazinearchive sfmagazines science_fiction_mags arizona-science-fiction-fanzines",
    "Board games, role-playing & zines": "gamemagazines zines",
    "Electronics & radio": "electronicsmagazines radiomagazines tektronix-newsletters dlarc-magazines"\
                           " 73-magazine radcommagazine canadianamateurmag radiomirror",
    "Music & audio": "musicmagazines audiomagazines dulcimer-players-news newamberolagraphic antiquephonographmonthly"\
                     " audiohistory etude_music_mag thephonogram disquesmagazine",
    "Film & television": "cinemamagazines videomagazines japanese-movie-programs",
    "Photography": "photographymagazines argus-newsletters",
    "Architecture, art & design": "usmodernist artmagazines tattoomagazines",
    "Sports": "sportsmagazines chicago-bear-report mid-atlantic-thoroughbred",
    "Cars, trains, planes & boats": "transportationmagazines convairnewsletters rail-brochures aviationweek",
    "Travel & regions": "travelmagazines regional_culture_magazines jpn-brochures",
    "Science": "sciencemagazines",
    "History": "historymagazines",
    "Military & weapons": "militarymagazines gunmagazines survivalmagazines",
    "Business": "businessmagazines fund-and-stock-reports publicsafetymagazines firefightingmagazines",
    "Religion": "faithmagazines",
    "Politics": "politicalmagazines",
    "News": "newsmagazines newspapers opc-archive sparkmagazine",
    "Health & fitness": "healthandfitnessmagazines",
    "Food": "foodmagazines",
    "House, garden & crafts": "househomemagazines knittingmagazines horticultural-magazines",
    "Fashion & lifestyle": "fashionmagazines lifestylemagazines",
    "Humour": "humor_magazines",
    "Children": "kidmagazines",
    "Hobby & outdoors": "hobbymagazines outdoormagazines nz-beekeeping harbor-soaring-society-newsletters"\
                        " modelengineer",
    "Literature & academic": "writingmagazines academicmagazines schoolmagazines collegemagazines",
    LETTERS: "newsletters",
    OTHER: "",
}
# Magazines that archive.org doesn't mark as adult, or not all of their issues (name_key).
ADULT_KEYS = frozenset("""playboy penthouse hustler playgirl mayfair knave swank oui razzle fiesta clubinternational
    clubmag menonly futuresex barelylegal avnadultvideonews adultvideonews adultpcguide techgian jockeroticnovels
    pcangel pasocomparadise bugbug chickmagazine nudesstudio""".split())
ORDER = {g: n for n, g in enumerate(GENRES)}
BY_COLLECTION = {c: g for g, cs in GENRES.items() for c in cs.split()}
SORTS = {"views": "Most viewed", "n": "Most issues", "name": "Name", "y0": "Oldest first", "y1": "Newest first"}

_MONTHS = rf"(?:(?:{MONTH_ALT})\b\.?|spring|summer|autumn|fall|winter)"
_LEAD_RE = re.compile(r"^(?:(?:18|19|20)\d\d(?:[.\-_ ]?(?:0[1-9]|1[0-2])(?:[.\-_ ]?[0-3]\d)?)?(?!\d)[\s.,\-–—_:]*"
                      rf"(?:{_MONTHS}[\s.,\-–—_:]+)?|{_MONTHS}\s*[\-–—]\s+"
                      rf"|{_MONTHS}\s+(?:\d{{1,2}},?\s+)?(?:18|19|20)\d\d[\s\-–—:]+)(?=.*[^\W\d_]{{2}})", re.I)
NUMBERED = 5
_NUMBERED_RE = re.compile(r"^(\d{1,4}\s+)?(\S.*?[^\W\d_].*?)(\s+\d{1,4})?$")
_TAIL_RE = re.compile(
    r"(?:(?<=[^\W\d_])(?:18|19|20)\d\d(?=\D|\d\d(?!\d)|\d{4}(?!\d)|$)"      # ScientificAmerican1897v076n02
    r"|(?<=\S)[\s.\-–—_\[(]+(?:v(?:ol)?\.?\s*\d+\s*[\s.\-_#]*(?:n|no|i|iss|nr)?\.?\s*\d*\b"     # v39 n04, V10 N52, v01n01
    r"|(?:18|19|20)\d{4}(?:\d\d)?(?!\d)"                                    # 201205, 20110709
    r"|(?:ausgabe|n[uú]mero|number|n°|nº|№|heft|jrg|vol|volume|issue|nr|no|e|n)\.?\s*(?:[\d#]|$)"
    rf"|{_MONTHS}(?:\s*[&/\-–,]\s*{_MONTHS}?)*\s*$)).*$", re.I | re.S)


def title_name(title: str) -> str:
    """The magazine's name in a title. Goes further than find.magazine_name, which also has to match the library."""
    from .find import magazine_name
    t = title.strip()
    t = t[m.end():] if (m := _LEAD_RE.match(t)) else t
    t = magazine_name(t)
    cut = _TAIL_RE.sub("", t).strip(" -–—~:;,([|/._")
    return cut if len(re.findall(r"[^\W\d_]", cut)) > 1 else t


# What is left of a title that doesn't name its magazine.
_NAMELESS_RE = re.compile(rf"(?:{_MONTHS}|vol(?:ume)?|no|nr|number|issue|edition|magazine|newsletter|bulletin|[\W\d_]|\b\w\b)*",
                          re.I)
_MIXED_RE = re.compile(r"misc|inbox|unsorted|contribution|clipping|pack", re.I)


def collection_name(collections_: str | None, names: dict) -> str | None:
    """The magazine that an issue's archive.org collection is about."""
    for c in (collections_ or "").split():
        if c in names and c not in BY_COLLECTION and not _MIXED_RE.search(c + names[c]):
            return re.sub(r"\s+(?:archives?|collection|newsletters)$", "", names[c].strip(), flags=re.I) or None
    return None


def genre_of(collections_: str | None) -> str | None:
    found = [BY_COLLECTION[c] for c in (collections_ or "").split() if c in BY_COLLECTION]
    return ADULT if ADULT in found else min(found, key=ORDER.get, default=None)


# ---------- grouping ----------

class _Mag:
    __slots__ = ("names", "genres", "languages", "counts", "idents")

    def __init__(self):
        self.names, self.genres, self.languages = (collections.Counter() for _ in range(3))
        self.counts, self.idents = {}, []

    def add(self, source, ident, name, genre, languages, year, views):
        self.names[name] += 1
        if genre:
            self.genres[genre] += 1
        self.languages.update(l for l in languages if l in archive_org.LANGS)
        self.idents.append((source, ident))
        c = self.counts.setdefault(source, [0, None, None, 0, None, -1])   # n, y0, y1, views, cover, its views
        c[0] += 1
        if year:
            c[1], c[2] = min(c[1] or year, year), max(c[2] or year, year)
        c[3] += views
        if views > c[5]:
            c[4], c[5] = ident, views

    def merge(self, other: "_Mag"):
        for mine, theirs in ((self.names, other.names), (self.genres, other.genres), (self.languages, other.languages)):
            mine.update(theirs)
        self.idents += other.idents
        for source, (n, y0, y1, views, cover, top) in other.counts.items():
            c = self.counts.setdefault(source, [0, None, None, 0, None, -1])
            c[0] += n
            c[1] = min((y for y in (c[1], y0) if y), default=None)
            c[2] = max((y for y in (c[2], y1) if y), default=None)
            c[3] += views
            if top > c[5]:
                c[4], c[5] = cover, top

    @property
    def name(self) -> str:
        """The usual spelling, but "Scientific American" rather than "ScientificAmerican"."""
        return max(self.names, key=lambda n: (" " in n, self.names[n], n))

    @property
    def genre(self) -> str:
        if name_key(self.name) in ADULT_KEYS:
            return ADULT
        # Newsletters are only that when nothing better is known.
        return max(self.genres, key=lambda g: (g != LETTERS, self.genres[g], -ORDER[g]), default=OTHER)


def _join_numbered(mags) -> None:
    """Join "RCM magazine 48", "RCM magazine 51", ...: many small titles that only differ in a number are issues.
    A number that belongs to the name ("Commodore 64") comes with many issues, or without many variants."""
    variants = collections.defaultdict(list)
    for key, m in mags.items():
        if len(m.idents) < NUMBERED and (n := _NUMBERED_RE.match(m.name)) and bool(n[1]) != bool(n[3]):
            variants[name_key(n[2])].append((key, n[2]))
    for core, found in variants.items():
        if core and len(found) >= NUMBERED:
            joined = mags[core]
            for key, name in found:
                m = mags.pop(key)
                m.names = collections.Counter({name: len(m.idents)})
                joined.merge(m)


def _stamp(con) -> list:
    """Changes whenever a listing does."""
    rows = con.execute("SELECT key, substr(value, 1, 30) FROM state WHERE key IN ('updated_at', 'collections')"
                       " OR key LIKE 'web:%' ORDER BY key")
    return [VERSION] + [list(r) for r in rows]


def connect():
    con = catalog.connect()
    con.executescript(SCHEMA)
    con.create_function("fold", 1, fold, deterministic=True)
    return con


def rebuild() -> int:
    """Group all listed issues per magazine. Returns the number of magazines."""
    from .sites import SITES
    con, mags = connect(), collections.defaultdict(_Mag)
    try:
        stamp, names = _stamp(con), (index.get_state(con, "collections") or {}).get("names", {})
        for r in con.execute("SELECT ident, title, year, language, downloads, collections FROM offer"):
            name = title_name(r["title"])
            if _NAMELESS_RE.fullmatch(name):
                name = collection_name(r["collections"], names) or name
            languages = archive_org._languages({"language": json.loads(r["language"])}) if r["language"] else []
            mags[name_key(name) or name.lower()].add(archive_org.NAME, r["ident"], name, genre_of(r["collections"]),
                                                     languages, r["year"], r["downloads"])
        for r in con.execute("SELECT source, ident, name, key, year, language FROM web_offer"):
            site = SITES.get(r["source"])
            mags[r["key"] or r["name"].lower()].add(r["source"], r["ident"], r["name"], site and site.genre,
                                                    [r["language"]], r["year"], 0)
        _join_numbered(mags)
        with con:   # readers keep seeing the old tables until this is done
            for t in ("browse_mag", "browse_count", "browse_item"):
                con.execute(f"DELETE FROM {t}")
            for n, (key, m) in enumerate(mags.items(), 1):
                language = m.languages.most_common(1)
                con.execute("INSERT INTO browse_mag VALUES (?,?,?,?,?)",
                            (n, key, m.name, m.genre, language[0][0] if language else None))
                con.executemany("INSERT INTO browse_count VALUES (?,?,?,?,?,?,?)",
                                [(n, s, *c[:5]) for s, c in m.counts.items()])
                con.executemany("INSERT INTO browse_item VALUES (?,?,?)", [(n, *i) for i in sorted(m.idents)])
            index.set_state(con, browse=stamp)
    finally:
        con.close()
    return len(mags)


_building = threading.Lock()


def ensure() -> bool:
    """Start a rebuild in the background if a listing changed. False while there is nothing to show yet."""
    con = connect()
    try:
        have, now = index.get_state(con, "browse"), _stamp(con)
    finally:
        con.close()
    if have != now and _building.acquire(blocking=False):
        def run():
            try:
                rebuild()
            finally:
                _building.release()
        threading.Thread(target=run, daemon=True).start()
    return have is not None


# ---------- use by the app ----------

def fold(key: str) -> str:
    """For sorting and picking by letter: "élan" is with the E. The key has no "The" and punctuation."""
    return "".join(c for c in unicodedata.normalize("NFKD", key.lower()) if not unicodedata.combining(c))


INITIALS = {**{c: c.upper() for c in "abcdefghijklmnopqrstuvwxyz"}, "0-9": "0–9", "other": "Other"}


def _wanted(languages, adult: bool) -> tuple[str, list]:
    """SQL for the magazines to show: in these languages (None: any) or without a label, and with or without adult ones."""
    where, args = "", []
    if languages is not None:
        where += f" AND (m.language IS NULL OR m.language IN ({','.join('?' * len(languages))}))"
        args += languages
    if not adult:
        where += " AND m.genre<>?"
        args.append(ADULT)
    return where, args


def _on(sources) -> tuple[str, list]:
    sources = list(sources)
    return f"source IN ({','.join('?' * len(sources))})", sources


def _mags(sources, where="", args=(), few=False):
    """SQL for the magazines with their totals over these sources."""
    on, on_args = _on(sources)
    return (f"SELECT m.*, SUM(c.n) AS n, MIN(c.y0) AS y0, MAX(c.y1) AS y1, SUM(c.views) AS views,"
            f" MAX(CASE WHEN c.source='{archive_org.NAME}' THEN c.cover END) AS cover,"
            f" GROUP_CONCAT(c.source, ', ') AS sources FROM browse_mag m JOIN browse_count c ON c.mag_id=m.id"
            f" WHERE c.{on}{where} GROUP BY m.id{'' if few else f' HAVING SUM(c.n)>={FEW}'}", [*on_args, *args])


def genres(sources, language: str = "", few: bool = False, languages=None, adult: bool = True) -> list[dict]:
    """[{'name', 'mags', 'issues', 'top': [names]}] in a fixed order, empty genres left out."""
    where, args = _wanted(languages, adult)
    if language:
        where += " AND m.language=?"
        args.append(language)
    sql, args = _mags(sources, where, args, few)
    con, out = connect(), {}
    try:
        for r in con.execute(f"SELECT name, genre, n FROM ({sql}) ORDER BY views DESC, n DESC", args):
            g = out.setdefault(r["genre"], {"name": r["genre"], "mags": 0, "issues": 0, "top": []})
            g["mags"] += 1
            g["issues"] += r["n"]
            if len(g["top"]) < 6:
                g["top"].append(r["name"])
    finally:
        con.close()
    return sorted(out.values(), key=lambda g: ORDER.get(g["name"], 99))


def magazines(sources, genre: str = "", language: str = "", q: str = "", sort: str = "views", few: bool = False,
              page: int = 1, letter: str = "", languages=None, adult: bool = True) -> tuple[list, int]:
    """(one page of magazines, how many there are). `letter` is a key of INITIALS."""
    where, args = _wanted(languages, adult)
    if letter == "0-9":
        where += " AND fold(m.key) GLOB '[0-9]*'"
    elif letter == "other":
        where += " AND fold(m.key) NOT GLOB '[a-z0-9]*'"
    elif letter in INITIALS:
        where += " AND fold(m.key) GLOB ?"
        args.append(letter + "*")
    if genre:
        where += " AND m.genre=?"
        args.append(genre)
    if language:
        where += " AND m.language=?"
        args.append(language)
    for w in q.split():
        where += " AND m.name LIKE ? ESCAPE '\\'"
        args.append("%" + re.sub(r"([\\%_])", r"\\\1", w) + "%")
    order = {"n": "n DESC", "name": "fold(key) GLOB '[a-z]*' DESC, fold(key)", "y0": "y0 IS NULL, y0",
             "y1": "y1 IS NULL, y1 DESC"}.get(sort, "views DESC, n DESC")
    sql, args = _mags(sources, where, args, few)
    con = connect()
    try:
        total = con.execute(f"SELECT COUNT(*) FROM ({sql})", args).fetchone()[0]
        rows = con.execute(f"SELECT * FROM ({sql}) ORDER BY {order}, name COLLATE NOCASE LIMIT ? OFFSET ?",
                           (*args, PER_PAGE, (max(page, 1) - 1) * PER_PAGE)).fetchall()
    finally:
        con.close()
    return rows, total


def magazine(sources, key: str, year: str = "", page: int = 1) -> dict | None:
    """One magazine: {'mag', 'years': [(year, n)], 'year', 'hits', 'shown', 'pages'}; None if it isn't there.
    `year` is a year, 'none' (no date) or 'all'."""
    from .find import Hit, _order
    from .sites import SITES
    on, on_args = _on(sources)
    con = connect()
    try:
        sql, args = _mags(sources, " AND m.key=?", [key], few=True)
        mag = con.execute(sql, args).fetchone()
        if not mag:
            return None
        rows = con.execute(
            f"SELECT 0 AS web, o.year, o.id, i.source FROM browse_item i JOIN offer o ON o.ident=i.ident"
            f" WHERE i.mag_id=? AND i.source='{archive_org.NAME}' AND i.{on}"
            f" UNION ALL SELECT 1, w.year, w.id, i.source FROM browse_item i JOIN web_offer w"
            f" ON w.source=i.source AND w.ident=i.ident WHERE i.mag_id=? AND i.{on}",
            (mag["id"], *on_args, mag["id"], *on_args)).fetchall()
        years = sorted(collections.Counter(r["year"] for r in rows).items(), key=lambda y: (y[0] is None, y[0] or 0))
        if not (year in ("all", "none") or year.isdigit() and int(year) in dict(years)):
            year = "all" if len(rows) <= ISSUES or not years else str(years[0][0] or "none")
        if year != "all":
            rows = [r for r in rows if r["year"] == (None if year == "none" else int(year))]
        hits = []
        for r in rows:
            if r["web"]:
                w = con.execute("SELECT * FROM web_offer WHERE id=?", (r["id"],)).fetchone()
                if w and r["source"] in SITES:
                    hits.append(Hit(r["source"], SITES[r["source"]]._offer(w), [w["language"]] if w["language"] else [],
                                    None))
            elif o := con.execute("SELECT * FROM offer WHERE id=?", (r["id"],)).fetchone():
                hits.append(archive_org.hit_from(index._doc(o)))
    finally:
        con.close()
    hits.sort(key=_order)
    pages = max(1, -(-len(hits) // ISSUES))
    page = min(max(page, 1), pages)
    return {"mag": mag, "years": years, "year": year, "shown": len(hits), "page": page, "pages": pages,
            "hits": hits[(page - 1) * ISSUES:page * ISSUES]}


def listings() -> dict:
    """{source: (issues listed, read at)} for the settings page."""
    con = catalog.connect()
    try:
        out = {r[0]: (r[1], index.get_state(con, f"web:{r[0]}"))
               for r in con.execute("SELECT source, COUNT(*) FROM web_offer GROUP BY source")}
        out[archive_org.NAME] = (con.execute("SELECT COUNT(*) FROM offer").fetchone()[0],
                                 index.get_state(con, "updated_at"))
    finally:
        con.close()
    return out


def main():
    t = time.time()
    print(f"{rebuild()} magazines ({time.time() - t:.0f}s)", flush=True)


if __name__ == "__main__":
    main()
