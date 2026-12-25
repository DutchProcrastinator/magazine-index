"""Outside sources: what other sites offer, compared with the library.

One module (or `catalog.Site`) per site with `search(series_name, language) -> list[Offer]`. Offers are stored in
`source_item`; whether an issue is missing is worked out live by `compare()`, so it follows
the library. Nothing is downloaded here (see `magindex/download.py`).
CLI: python -m magindex.sources [--series ID ...]
"""
import argparse
import re
import time
from dataclasses import dataclass

from .. import db
from ..parse import MONTH_ALT, MONTH_NAMES, day_of, parse_path

REGIONS = {"usa": "us", "us": "us", "uk": "uk", "gb": "uk"}
REGION_RE = re.compile(r"\b(USA?|UK|GB)\b")
OTHER_REGION_RE = re.compile(
    r"\b(aus|australian?|brazil|brasil|german[y]?|deutsch\w*|french|france|spanish|espa\w+|ital\w+|swedish|sweden"
    r"|russian?|polish|polska|greek|greece|turkish|turkey|japan(?:ese)?|korean?|portug\w+|norw\w+|danish|finnish"
    r"|czech|hungar\w+|india)\b", re.I)
BUNDLE_RE = re.compile(r"\b(collection|complete|jaargang(?:en)?|archive|full run|magazines|issues|volumes|pack)\b", re.I)
DISC_RE = re.compile(r"\b(?:cd[- ]?roms?|(?:cover ?)?(?:cds?|dis[ck]s?|dvds?)|floppy)\b", re.I)
# Country codes in archive names: "Video Games (1993-05)(Markt & Technik)(DE)".
OTHER_COUNTRY_RE = re.compile(r"\((?:DE|FR|ES|IT|SE|NO|DK|FI|PL|RU|CZ|HU|GR|TR|PT|BR|JP|KR|AT|CH)\)")
# What may directly follow the magazine's name. Anything else is another title ("PLAY Meter", "COMPUTE!'s Gazette").
FOLLOW_RE = re.compile(
    r"^(?:$|\d|['’]\d|[#№]|(?:issues?|iss|numbers?|nr|no|n|vol|volume|v|jaargang(?:en)?|collection|complete|archive|full run|magazines"
    r"|january|" + MONTH_ALT + r")(?![a-z]))", re.I)


@dataclass
class Offer:
    ident: str            # item id at the source
    file: str             # file inside a bundle, '' for a single-issue item
    title: str
    url: str              # page to look at
    size: int | None
    issue: str | None
    volume: int | None
    year: int | None
    month: int | None
    region: str | None


def base_name(name: str) -> tuple[str, str | None]:
    """'PC Gamer USA' -> ('PC Gamer', 'us')."""
    m = re.fullmatch(r"(.+?)\s+\(?(USA|US|UK)\)?", name)
    return (m.group(1), REGIONS[m.group(2).lower()]) if m else (name, None)


def _squash(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[_:,\-–—.()\[\]/|]+", " ", s)).strip()


def title_rest(title: str, name: str) -> str | None:
    """The part of a title after the magazine's name; None if it is another magazine."""
    t, n = _squash(title), _squash(name)
    m = re.match(r"(?:the )?" + re.escape(re.sub(r"^the ", "", n, flags=re.I)) + r"(?!\w)", t, re.I)
    if not m or OTHER_REGION_RE.search(t) or DISC_RE.search(t[m.end():]):
        return None
    rest = t[m.end():].strip()
    while True:
        r = re.sub(r"^(?:magazine|USA?|UK|GB|the)(?!\w)\s*", "", rest, flags=re.I)
        if r == rest:
            break
        rest = r
    return rest if FOLLOW_RE.match(rest) else None


def name_key(name: str) -> str:
    """'The PC World Magazine' and 'PCWorld' are the same magazine, and so are 'Tips & Tricks', 'Tips and Tricks' and 'Tips Tricks'."""
    return re.sub(r"[\W_]+", "", re.sub(r"^the | magazine$|\band\b", "", name.strip().lower()))


def _possessive(title: str, name: str) -> bool:
    """"Ahoy!'s AmigaUser" and "The Gamer's Connection" are other magazines."""
    return bool(re.match(r"(?:the )?" + re.escape(re.sub(r"^the ", "", _squash(name), flags=re.I)) + r"['’]\D", _squash(title), re.I))


def region_of(title: str) -> str | None:
    m = REGION_RE.search(_squash(title))
    return REGIONS[m.group(1).lower()] if m else None


def parse_offer(name: str, text: str):
    """(issue, volume, year, month, kind) from a title or file name, with the magazine's name taken out."""
    text = re.sub(r"\.(?:pdf|cb[rz7]|zip|rar)$", "", text, flags=re.I)
    text = re.sub(r"^\s*(?:the )?" + re.escape(name) + r"(?!\w)", "", text, flags=re.I)
    if len(words := name.split()) > 1:   # "YourSinclair80_Aug_1992"
        text = re.sub(r"^\s*" + "".join(map(re.escape, words)) + r"(?=[\d_\-])", "", text, flags=re.I)
    text = re.sub(r"(?<!\d)((?:19|20)\d\d)[_ ](0[1-9]|1[0-2])(?!\d)", r"\1-\2", text)   # 1989_08
    p = parse_path(f"! x/x/x {text}.pdf")
    return p.issue, p.volume, p.year, p.month, p.kind


MONTH_START_RE = re.compile(r"\s*\d+[\s\-_.(]*(?:" + MONTH_ALT + r")\b", re.I)
NOISE_RE = re.compile(r"\b(?:the|magazine|mag|usa?|uk|gb|issues?|iss|numbers?|nr|no|n|vol|volume|v|jaargang(?:en)?|scan|part"
                      r"|" + MONTH_ALT + r")\b|[^\w\s]", re.I)


def _letters(s: str) -> str:
    return re.sub(r"[\W\d_]+", "", s).lower()


def names_other(file: str, name: str) -> bool:
    """A file in a set that seems to belong to another magazine: mixed bundles hold several.
    Files without a name ("070.pdf"), with this magazine's name or with its initials are fine."""
    stem = file.rsplit("/", 1)[-1].rsplit(".", 1)[0].replace("_", " ")
    base = _letters(re.sub(r"^the ", "", name, flags=re.I))
    own = _letters(re.sub(r"^the ", "", _squash(stem), flags=re.I))
    if base and own.startswith(base):   # "Retro" is not "RetroMagazine 45", but "EDGE" is "EDGEmagazine 45"
        return title_rest(stem, name) is None and not re.match(
            re.escape(base) + r"(?:$|magazine|issue|vol|no|nr|uk|us|" + MONTH_ALT + ")", own)
    lead = _letters(NOISE_RE.sub(" ", re.split(r"\d", _squash(stem), maxsplit=1)[0]))
    if not lead:
        lead = _letters(NOISE_RE.sub(" ", re.sub(r"\d+", " ", stem)))
        return len(lead) > 3 and base not in lead and bool(re.match(r"\s*\d", stem)) \
            and not MONTH_START_RE.match(stem)
    words = re.findall(r"\w+", name)
    initials = {"".join(w[0] for w in words).lower(),
                "".join(w[0] for w in words if w.lower() not in ("the", "of", "and")).lower()}
    return base not in lead and lead not in initials


# ---------- switching sources on and off ----------

def switched_off(con) -> set[str]:
    return {r[0] for r in con.execute("SELECT source FROM source_off")}


def switch(con, on, names) -> None:
    """Of the sources `names`, only those in `on` stay on. Their listings and offers are kept."""
    with con:
        con.execute("DELETE FROM source_off")
        con.executemany("INSERT INTO source_off (source) VALUES (?)", [(n,) for n in names if n not in on])


# ---------- storage and comparison ----------

def store(con, source: str, series_id: int, offers) -> None:
    con.execute("DELETE FROM source_item WHERE source=? AND series_id=?", (source, series_id))
    con.executemany(
        "INSERT OR IGNORE INTO source_item (source, series_id, ident, file, title, url, size, issue, volume, year,"
        " month, region) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        [(source, series_id, o.ident, o.file, o.title, o.url, o.size, o.issue, o.volume, o.year, o.month, o.region)
         for o in offers])
    con.commit()


def _number(s) -> str:
    return (s or "").lstrip("0").lower()


def _same_issue(offer, item) -> bool:
    """For two issues of the same month: weeklies have several, told apart by day or by number."""
    days = day_of(offer["title"]), day_of(item["title"])
    if all(days):
        return days[0] == days[1]
    a, b = _number(offer["issue"]), _number(item["issue"])
    if a.isdigit() and b.isdigit() and offer["volume"] == item["volume"]:
        # Further apart it is another way of numbering the same issue.
        return not 1 <= abs(int(a) - int(b)) <= 4
    return True


def _status(offer, items, own_region, siblings, undated: str = "unsure") -> str:
    """have | missing | unsure. Only says 'missing' when neither number nor date is in the library.
    `undated`: the answer for a dated offer when the library has that number without a year."""
    if own_region and offer["region"] and offer["region"] != own_region:
        return "other"
    nums = {_number(i["issue"]) for i in items}
    volnums = {(i["volume"], _number(i["issue"])) for i in items}
    num = _number(offer["issue"]) or None
    date = (offer["year"], offer["month"]) if offer["year"] and offer["month"] else None
    if date and any((i["year"], i["month"]) == date and _same_issue(offer, i) for i in items):
        return "have"
    if num and offer["volume"]:   # numbering restarts per volume: a bare number proves nothing
        if (offer["volume"], num) in volnums:
            return "have"
        return "missing" if date and not (siblings and not offer["region"]) else "unsure"
    if num and num in nums:
        same = [i for i in items if _number(i["issue"]) == num]
        years = [i["year"] for i in same if i["year"]]
        # The same number years apart is a restarted numbering or a namesake. One year off is usually a sloppy date,
        # but a low number can also be next year's ("Kijk 2010 9").
        slack = 0 if num.isdigit() and int(num) <= 13 else 1
        if offer["year"] and years and all(abs(y - offer["year"]) > slack for y in years):
            return "unsure"
        return undated if offer["year"] and not years else "have"
    if not num and not date:
        return "unsure"
    if siblings and not offer["region"]:   # PC Gamer without US/UK
        return "unsure"
    return "missing"


def run_years(run: str | None, own_years) -> tuple[int, int] | None:
    """First and last year of a series' `run` ("July 1993 – "), stretched to the years in the library: some runs come
    from the wrong Wikipedia page."""
    years = [int(y) for y in re.findall(r"\b(?:18|19|20)\d\d\b", run or "")]
    if not years:
        return None
    still_runs = re.search(r"(?:[-–—]|present|heden|now)\s*$", run.strip(), re.I)
    return min([*years, *own_years]), 9999 if still_runs else max([*years, *own_years])


def _namesake(o, run, not_names) -> bool:
    """An offer that carries the name but is another magazine: from another country, from years in which this one
    wasn't published, or with one of the words the user gave (`series.not_names`)."""
    if OTHER_COUNTRY_RE.search(o["title"]) or OTHER_REGION_RE.search(o["file"].rpartition("/")[0]):
        return True
    if run and o["year"] and not run[0] - 1 <= o["year"] <= run[1] + 1:
        return True
    text = f"{o['ident']}\n{o['file']}\n{o['title']}".lower()
    return any(w in text for w in not_names)


def _same_month(a, b) -> bool:
    """Whether two numbers, as (volume, number), given for one month mean the same issue: with and without the volume,
    or counted per volume and from the start. Close together they are two issues of a weekly."""
    if a[0] and b[0] and a[0] != b[0]:
        return False
    if a[1] == b[1]:
        return True
    return a[1].isdigit() and b[1].isdigit() and bool(a[0] or b[0]) and abs(int(a[1]) - int(b[1])) > 4


def _merge_numberings(groups, items=()) -> None:
    # "Vol. 2 No. 8" and an undated "#20" of a monthly, if the date of an issue in the library confirms the count.
    known = [(int(i["issue"]), i["year"] * 12 + i["month"]) for i in items
             if (i["issue"] or "").isdigit() and i["year"] and i["month"] and (i["volume"] or 1) == 1]
    for key in [k for k in groups if len(k) == 2 and k[0] and k[1].isdigit() and int(k[1]) <= 12]:
        n = (key[0] - 1) * 12 + int(key[1])
        date = next((o["year"] * 12 + o["month"] for o in groups[key] if o["year"] and o["month"]), None)
        if date and (None, str(n)) in groups and any(n - m == date - d for m, d in known):
            groups[key] += groups.pop((None, str(n)))
    months = {}
    for key, offers in groups.items():
        if len(key) == 2 and (d := {(o["year"], o["month"]) for o in offers if o["year"] and o["month"]}):
            months.setdefault(min(d), []).append(key)
    for keys in months.values():
        if len(keys) == 2 and _same_month(*keys):
            groups[keys[0]] += groups.pop(keys[1])


def compare(con, series_id: int) -> dict:
    """Offers for a series that the library lacks: {'missing': [(label, [offers])], 'unsure': [...]}."""
    series = con.execute("SELECT * FROM series WHERE id=?", (series_id,)).fetchone()
    base, region = base_name(series["name"])
    names = [r[0] for r in con.execute("SELECT name FROM series WHERE library_id=? AND id<>?",
                                       (series["library_id"], series_id))]
    others = [base_name(n) for n in names]
    same_name = [r for n, r in others if n.lower() == base.lower()]
    siblings = bool(same_name)
    # "Compute!'s Gazette" also begins with "COMPUTE!": those offers belong to the magazine with the longer name.
    longer = [n for n, _ in others if len(name_key(n)) > len(name_key(base)) and n.lower().startswith(base.lower())]
    not_names = [w.strip().lower() for w in (series["not_names"] or "").split(",") if w.strip()]
    items = con.execute("SELECT title, issue, volume, year, month FROM item WHERE series_id=? AND missing=0",
                        (series_id,)).fetchall()
    run = run_years(series["run"], [i["year"] for i in items if i["year"]])
    groups, unsure, days = {}, [], {}
    for o in con.execute("SELECT * FROM source_item WHERE series_id=?"
                         " AND source NOT IN (SELECT source FROM source_off) ORDER BY year IS NULL, year, month,"
                         " CAST(issue AS INTEGER), title", (series_id,)):
        if not region and o["region"] in same_name and o["region"]:   # "Play (UK)" has its own series next to "PLAY"
            continue
        if any(title_rest(o["title"], n) is not None for n in longer):
            continue
        st = _status(o, items, region, siblings)
        if st == "missing" and o["file"] and names_other(o["file"], base):
            st = "unsure"
        if st == "missing" and (_namesake(o, run, not_names) or _possessive(o["title"], base)):
            st = "unsure"
        if st == "missing":
            num = (o["issue"] or "").lstrip("0")
            if num:
                groups.setdefault((o["volume"], num), []).append(o)
            else:
                days.setdefault((o["year"], o["month"]), {}).setdefault(day_of(o["title"]), []).append(o)
        elif st == "unsure":
            unsure.append(o)
    for date, by_day in days.items():
        if len([d for d in by_day if d]) > 1:   # a weekly
            groups.update({(*date, "date", d or 0): offers for d, offers in by_day.items()})
        else:
            groups[(*date, "date")] = [o for offers in by_day.values() for o in offers]
    _merge_numberings(groups, items)
    # One site gives only a date, another also the number: the same issue, unless a month has several.
    by_date = {}
    for key, offers in groups.items():
        if len(key) == 2:
            for d in {(o["year"], o["month"]) for o in offers if o["year"] and o["month"]}:
                by_date.setdefault(d, []).append(key)
    for key in [k for k in groups if len(k) == 3]:
        same = by_date.get(key[:2], [])
        if len(same) == 1:
            groups[same[0]] += groups.pop(key)
    out = []
    for offers in groups.values():
        o = max(offers, key=lambda o: (bool(o["issue"]), bool(o["month"]), bool(o["year"])))
        day = day_of(o["title"]) if o["month"] and not o["issue"] else None
        date = " ".join(str(x) for x in (day, MONTH_NAMES[o["month"] or 0], o["year"]) if x)
        num = (f"Vol. {o['volume']} " if o["volume"] else "") + (f"#{o['issue']}" if o["issue"] else "")
        out.append((" · ".join(x for x in (num.strip(), date) if x), offers))
    out.sort(key=lambda g: min(int(re.match(r"\d+", o["issue"] or "")[0]) if re.match(r"\d+", o["issue"] or "")
                               else 10**6 for o in g[1]))
    return {"missing": out, "unsure": unsure}


def library_series(con) -> list:
    """The magazines that can be looked up: those with issues in the library."""
    return con.execute(
        "SELECT series.* FROM series JOIN library ON library.id=series.library_id"
        " WHERE library.kind='magazines' AND EXISTS (SELECT 1 FROM item WHERE series_id=series.id AND missing=0)"
        " ORDER BY series.name COLLATE NOCASE").fetchall()


def look_up(con, series, site) -> int:
    """Ask one site for a magazine and store what it offers. Returns the number of offers; if the site fails, what
    was found before stays."""
    offers = site.search(base_name(series["name"])[0], series["language"])
    store(con, site.NAME, series["id"], offers)
    return len(offers)


def check_series(con, sites, only=None) -> int:
    """Look up the magazines of the library at these sites and store the offers. Returns the number of failures."""
    rows = [r for r in library_series(con) if not only or r["id"] in only]
    failed = 0
    for n, s in enumerate(rows, 1):
        t, offered = time.time(), 0
        for site in sites:
            try:
                offered += look_up(con, s, site)
            except Exception as e:
                failed += 1
                print(f"[{n}/{len(rows)}] {s['name']}: {site.NAME} failed: {e}", flush=True)
        if offered:
            c = compare(con, s["id"])
            print(f"[{n}/{len(rows)}] {s['name']}: {offered} offered, {len(c['missing'])} missing here,"
                  f" {len(c['unsure'])} unsure ({time.time() - t:.0f}s)", flush=True)
    return failed


def main():
    from .find import SOURCES
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--series", type=int, nargs="*", help="only these series ids")
    ap.add_argument("--source", nargs="*", choices=list(SOURCES), help="only these sites")
    a = ap.parse_args()
    db.init()
    con = db.connect()
    off = switched_off(con)
    failed = check_series(con, [s for n, s in SOURCES.items() if (n in a.source if a.source else n not in off)], a.series)
    if failed:
        raise SystemExit(f"{failed} lookups failed")
