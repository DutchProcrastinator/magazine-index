"""Filename/path parsing: series, issue, volume, year, month."""
import os
import re
from dataclasses import dataclass

MONTHS = {
    "january": 1, "jan": 1, "januari": 1,
    "february": 2, "feb": 2, "februari": 2,
    "march": 3, "mar": 3, "maart": 3, "mrt": 3,
    "april": 4, "apr": 4,
    "may": 5, "mai": 5, "mei": 5,
    "june": 6, "jun": 6, "juni": 6,
    "july": 7, "jul": 7, "juli": 7,
    "august": 8, "aug": 8, "augustus": 8,
    "september": 9, "sep": 9, "sept": 9,
    "october": 10, "oct": 10, "oktober": 10, "okt": 10,
    "november": 11, "nov": 11,
    "december": 12, "dec": 12,
    "spring": 3, "lente": 3, "voorjaar": 3,
    "summer": 6, "zomer": 6,
    "autumn": 9, "aut": 9, "fall": 9, "herfst": 9, "najaar": 9,
    "winter": 12, "christmas": 12, "holiday": 12, "xmas": 12, "kerst": 12,
}
MONTH_ALT = "|".join(sorted(MONTHS, key=len, reverse=True))
MONTH_RE = re.compile(r"\b(" + MONTH_ALT + r")\b", re.I)
YEAR_RE = re.compile(r"\b(19[6-9]\d|20[0-4]\d)\b")
# Between brackets a year can also be an older one; elsewhere 1942 may be anything, so there it only counts
# next to a month, right after the number, or when it would be the issue number otherwise (parse_path).
OLD_YEAR_RE = re.compile(r"\b(1[89]\d\d|20[0-4]\d)\b")
BARE_OLD_YEAR_RE = re.compile(r"19[0-5]\d")
OLD_DATE_RE = re.compile(r"\b(?:" + MONTH_ALT + r")\b\.?,?\s+(?:\d{1,2}(?:st|nd|rd|th)?,?\s+)?(1[89]\d\d)\b", re.I)
# A month without a year next to it only counts when it stands on its own ("Foo 12 March", "Foo May"), not as a word
# of a title ("Devil May Cry", "Before the Fall", "Winter Games").
_MONTH_WORD = r"(?<![^\W_])(?:" + MONTH_ALT + r")(?![^\W_])\.?"
_MONTHS_RUN = rf"({_MONTH_WORD}(?:[\s\-–/&+_,]*{_MONTH_WORD})*)"
_SEP = r"[\s\-–_.,/]*"
_DAY = r"(?:(?:[12]?\d|3[01])(?:st|nd|rd|th)?(?!\d))"
MONTH_YEAR_RE = re.compile(rf"{_MONTHS_RUN}{_SEP}(?:{_DAY}{_SEP})?(?:(?:18|19|20)\d\d(?!\d)|['’‘`]\d\d(?!\d))"
                           rf"|(?<!\d)(?:18|19|20)\d\d{_SEP}(?:{_DAY}{_SEP})?{_MONTHS_RUN}", re.I)
LONE_MONTH_RE = re.compile(rf"\d[\s\-–_.,/(]*{_MONTHS_RUN}"
                           rf"|(?:^|[(\[])[\s\-–_.,]*{_MONTHS_RUN}(?=[\s\-–_.,]*(?:\d|$|[()\[\]]|issue|vol))", re.I)
SHORT_YEAR_RE = re.compile(r"['’‘`](\d\d)\b")
ISSUE_RE = re.compile(r"(?:\bIssue|\bIss\.|\bNo\.?|\bNumber|#)\s*0*(\d+[A-Za-z]?)\b", re.I)
# "XBox Nation 08 (June 2003)": a bare number right before the date group
BARE_ISSUE_RE = re.compile(r"\s0*(\d{1,4})\s*\((?=[^()]*\b(?:18|19|20)\d\d\b)")
# "PC Gamer 2008-05"
YM_RE = re.compile(r"\b((?:19|20)\d\d)[-_.](0[1-9]|1[0-2])\b")
# last resort: any standalone 1-4 digit number ("cgw 167", "Retro Gamer 272", "EDGE-077-AUT-1999", "№44")
LOOSE_NUM_RE = re.compile(r"(?:^|\bI|[\s\-_.#№û])0*(\d{1,4})(?=$|[\s\-_.,)])")
VOLUME_RE = re.compile(r"\b(?:Vol\.?|Volume)\s*0*(\d+)\b", re.I)
SUPPLEMENT_RE = re.compile(r"\bsupplement", re.I)
ANNUAL_RE = re.compile(r"\bannual\b|\byearbook\b|\bjaarboek\b", re.I)
SPECIAL_DIR_RE = re.compile(r"\bspecials?\b|\bguides?\b", re.I)
SPECIAL_RE = re.compile(r"\bspecials?\b|\bguides?\b|\bhandbook\b|\bcode\s?book\b|\bbook\b|\bcollection\b"
                        r"|\bpresents\b|\bmanual\b|\bdirectory\b|\bindex\b|\bed\s?\d+\b|\bedition\b|\bcatalog", re.I)
MONTH_NAMES = ["", "January", "February", "March", "April", "May", "June", "July", "August",
               "September", "October", "November", "December"]
BOOK_EXTS = {".cbz", ".cbr", ".cb7", ".pdf", ".zip", ".rar", ".7z", ".epub"}


@dataclass
class Parsed:
    series: str
    language: str | None
    title: str
    issue: str | None
    volume: int | None
    year: int | None
    month: int | None
    date_label: str | None
    kind: str | None = None


def clean_dir(name: str) -> str:
    return name.lstrip("!").strip()


def title_from_filename(stem: str) -> str:
    """Series-ish title from a filename: text before Issue/Vol/No/(."""
    t = re.split(
        r"\s+[-–]?\s*(?:Issue|Iss\.|Vol\.?|Volume|No\.?|Number|#)\s*\d|\s+\(|\s+Issue\b|\s+\d+\s*(?:\(|$)",
        stem, maxsplit=1)[0]
    return t.strip(" -_") or stem


def month_in(text: str, series: str | None = None) -> int | None:
    """The month in a name without a date between brackets. `series` (magazines only) allows a month without a year."""
    m = MONTH_YEAR_RE.search(text)
    if not m and series is not None:
        m = LONE_MONTH_RE.search(re.sub(r"^\s*" + re.escape(series) + r"(?!\w)", "", text, flags=re.I))
    return MONTHS[MONTH_RE.search(next(filter(None, m.groups())).replace("_", " "))[1].lower()] if m else None


def parse_date(text: str, series: str | None = None):
    """Find (year, month, label) in a filename stem. Prefers the last (...) group with a year."""
    groups = [g for g in re.findall(r"\(([^()]*)\)", text) if OLD_YEAR_RE.search(g)]
    label = groups[-1].strip() if groups else None
    hay = label or text
    years = (OLD_YEAR_RE if label else YEAR_RE).findall(hay) or OLD_DATE_RE.findall(hay)
    year = int(years[0]) if years else None
    if year is None:
        # "PCZONE - 052 (July '97)": month plus a two-digit year with an apostrophe
        short = [g for g in re.findall(r"\(([^()]*)\)", text) if SHORT_YEAR_RE.search(g) and MONTH_RE.search(g)]
        if short:
            label = short[-1].strip()
            yy = int(SHORT_YEAR_RE.search(label).group(1))
            year = 1900 + yy if yy >= 50 else 2000 + yy
            m = MONTH_RE.search(label)
            return year, MONTHS[m.group(1).lower()], f"{MONTH_NAMES[MONTHS[m.group(1).lower()]]} {year}"
    if label:
        m = MONTH_RE.search(hay)
        month = MONTHS[m.group(1).lower()] if m else None
    else:
        month = month_in(text, series)
    if label is None and year:
        # e.g. "Total Gamer (Canada) April 2002": label = "<Month> <Year>" if adjacent
        mm = re.search(r"(?:\b(" + MONTH_ALT + r")\b[\s,-]*)?\b" + str(year) + r"\b", text, re.I)
        label = mm.group(0).strip() if mm else str(year)
    return year, month, label


_Y = r"((?:18|19|20)\d\d)"
_DAYS = [re.compile(p, re.I) for p in (
    rf"(?<!\d){_Y}(?P<sep>[-_. ]?)(?P<m>0[1-9]|1[0-2])(?P=sep)(?P<d>0[1-9]|[12]\d|3[01])(?!\d)",
    rf"\b(?P<m>{MONTH_ALT})\b\.?\s*(?P<d>[12]?\d|3[01])(?:st|nd|rd|th)?\s*,?\s+{_Y}\b",
    rf"(?<!\d)(?P<d>[12]?\d|3[01])(?:st|nd|rd|th)?\s+(?P<m>{MONTH_ALT})\b\.?,?\s+{_Y}\b")]


def day_of(text: str | None, sure: bool = False) -> int | None:
    """Day of the month in a title with a full date ("1960-01-04", "January 4, 1960", "4 Jan 1960"): weeklies need it.
    `sure` leaves out the last form, because "PC Zone 10 January 1994" is number 10."""
    for rx in _DAYS[:2] if sure else _DAYS:
        if m := rx.search(text or ""):
            return int(m["d"]) or None
    return None


def parse_path(relpath: str) -> Parsed:
    """relpath is relative to a library root, '/'-separated."""
    parts = relpath.split("/")
    fname = parts[-1]
    stem = os.path.splitext(fname)[0].replace("_", " ")
    dirs = parts[:-1]
    language = None
    if dirs and dirs[0].startswith("!"):
        language = clean_dir(dirs[0])
        dirs = dirs[1:]
    # Drop year subfolders ("1999") when choosing the series folder.
    folder_year = None
    folder_volume = None
    named = []
    for i, d in enumerate(dirs):
        if re.fullmatch(r"(18|19|20)\d\d", d.strip()):
            folder_year = int(d)
        elif m := re.fullmatch(r"(?:jaargang|volume|vol\.?)\s*0*(\d+)", d.strip(), re.I):
            folder_volume = int(m.group(1))
        elif re.fullmatch(r"\d{1,2}", d.strip()) and i and re.fullmatch(r"jaargangen|volumes", dirs[i - 1].strip(), re.I):
            folder_volume = int(d)  # "Power Unlimited/jaargangen/12/124.PDF"
        elif not re.fullmatch(r"jaargangen|volumes", d.strip(), re.I):
            named.append(clean_dir(d))
    series = named[0] if named else title_from_filename(stem)

    issue_m = ISSUE_RE.search(stem) or BARE_ISSUE_RE.search(stem)
    vol_m = VOLUME_RE.search(stem)
    # "cgw_2.3": volume 2, number 3
    vn = re.search(r"(?:^|[\s_-])0*(\d{1,2})\.0*(\d{1,2})$", stem)
    year, month, label = parse_date(stem, series if language else None)
    ym = YM_RE.search(stem)
    if ym and month is None:
        year, month = int(ym.group(1)), int(ym.group(2))
        label = f"{MONTH_NAMES[month]} {year}"
    issue = issue_m.group(1) if issue_m else None
    issue_end = issue_m.end() if issue_m else None
    volume = int(vol_m.group(1)) if vol_m else folder_volume
    if issue is None and vn and volume is None:
        volume, issue = int(vn.group(1)), vn.group(2)
    if issue is None and not ym:
        day = str(day_of(stem, sure=True))   # "January 4, 1960" is not number 4
        for m in LOOSE_NUM_RE.finditer(stem):
            n = m[1]
            if n == day:
                continue
            if language and year is None and BARE_OLD_YEAR_RE.fullmatch(n) and folder_year in (None, int(n)):
                year = int(n)   # "Foo 1955"
                continue
            if not (len(n) == 4 and (YEAR_RE.fullmatch(n) or n == str(year))) and not (vol_m and n == vol_m.group(1)):
                issue, issue_end = n, m.end()
                break
    if language and year is None and issue_end:   # "Foo 12 1955"
        if (m := re.match(r"[\s\-–_.,(]*(\d{4})(?!\d)", stem[issue_end:])) and BARE_OLD_YEAR_RE.fullmatch(m[1]) \
                and folder_year in (None, int(m[1])):
            year = int(m[1])
    if year and label is None:
        label = f"{MONTH_NAMES[month]} {year}" if month else str(year)
    if year is None:
        year = folder_year
    # Specials/Supplements subfolders count always; title words only for files without an
    # issue number ("Game Players Nintendo Guide Issue 15" is a regular issue).
    sub = " ".join(named[1:] + [n for n in named[:1] if re.search(r"\bspecials?\b", n, re.I)])
    if language is None:  # book libraries: no magazine kinds
        kind = None
    elif SUPPLEMENT_RE.search(sub + " " + stem):
        kind = "supplement"
    elif ANNUAL_RE.search(stem):
        kind = "annual"
    elif SPECIAL_DIR_RE.search(sub) or (not issue_m and SPECIAL_RE.search(stem)):
        kind = "special"
    else:
        kind = None
    return Parsed(
        series=series,
        language=language,
        title=stem,
        issue=issue,
        volume=volume,
        year=year,
        month=month,
        date_label=label,
        kind=kind,
    )


def natural_key(s: str):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", s)]
