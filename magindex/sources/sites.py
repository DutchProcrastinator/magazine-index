"""The sites read by catalog.py: how to get a list of issues out of each."""
import html
import json
import re
import urllib.error
import urllib.parse
from collections import Counter

from ..parse import MONTH_ALT
from .catalog import FILE_RE, Entry, Read, Site, pretty, read


def _stem(path: str) -> str:
    return FILE_RE.sub("", path.rsplit("/", 1)[-1])


# ---------- worldradiohistory.com: radio, electronics, music, computers ----------

WRH_HOMES = ("index.htm", "Home-Early.htm", "Home-Tech.htm", "Home-UK.htm", "Home-World.htm", "Home-DX.htm",
             "Home-Else.htm")
WRH_DEPTH = 2           # home page > magazine > decade
# Books, catalogs, ratings and the like; INTERNATIONAL holds magazines in other languages.
WRH_SKIP_RE = re.compile(r"bookshelf|catalog|INTERNATIONAL/|ratings|annuals?\b|yearbook|directory|directories|schematic"
                         r"|patents|manuals|callbook|logs-lists|station-albums", re.I)
WRH_PERIOD_RE = re.compile(r"(?:(?:18|19|20)?\d0'?s|(?:18|19|20)\d\d(?:[-_ ].*)?|(?:18|19|20)?\d0s?[-_ ].*|\d\d|V\d\d[-_ ].*|early|issues?|pdf)", re.I)
WRH_YEAR_END_RE = re.compile(r"[-_ ](?:(?:18|19|20)\d\d(?:-(?:18|19|20)\d\d)?|(?:(?:18|19|20)?\d0'?s))$", re.I)      # "BC-1948", "Radio-Age-20s"
# Folder names that are only an abbreviation.
WRH_NAMES = {"BC": "Broadcasting", "BE": "Broadcast Engineering", "BME": "BM/E", "RandR": "Radio & Records",
             "RD": "Radio Daily"}
WRH_MIXED_RE = re.compile(r"assorted|misc|other|magazines|archive-all|^UK$|^hd2$", re.I)


def wrh_name(path: str) -> str:
    """The folder names the magazine better than the file does ("PCW-1982-07-S-OCR.pdf")."""
    own = pretty(_stem(path)[:read(_stem(path)).start])
    for d in reversed(path.split("/")[:-1]):
        if WRH_PERIOD_RE.fullmatch(d):
            continue
        if WRH_MIXED_RE.search(d):
            return own
        d = re.sub(r"[-_ ](?:UK|USA?|Magazine)$", "", re.sub(r"^Archive[-_ ]", "", d, flags=re.I), flags=re.I)
        d = pretty(WRH_YEAR_END_RE.sub("", d))
        return WRH_NAMES.get(d, d)
    return own


def crawl_wrh(site):
    todo, seen = [(p, 0) for p in WRH_HOMES], set(p.lower() for p in WRH_HOMES)
    failed = 0
    while todo:
        path, depth = todo.pop(0)
        try:
            page = site.get(path)
        except (urllib.error.HTTPError, PermissionError) as e:   # dead links are normal here
            if depth == 0:
                raise
            if isinstance(e, urllib.error.HTTPError) and e.code != 404:
                failed += 1
                if e.code == 429 or failed > 20:   # still too fast after several waits: stop asking
                    raise
            continue
        for href, _ in page.links():
            p = site.path_of(href, path)
            if not p or p.lower() in seen or WRH_SKIP_RE.search(p) or not site.robots.allows("/" + p):
                continue
            if FILE_RE.search(p):
                seen.add(p.lower())
                yield Entry(p, wrh_name(p), read(_stem(p)))
            elif re.search(r"\.html?$", p, re.I) and depth < WRH_DEPTH:
                seen.add(p.lower())
                todo.append((p, depth + 1))


# ---------- vintageapple.org ----------

VA = {"byte": "BYTE", "pcworld": "PC World", "macworld": "Macworld", "macuser": "MacUser", "softalk": "Softalk",
      "develop": "develop"}
VA_YYMM_RE = re.compile(r"(?<=_)(\d\d)(0[1-9]|1[0-2])(?=_|$)")


def va_read(stem: str):
    """'SOFTALK_8204_v2_n08': the date is YYMM."""
    r = read(VA_YYMM_RE.sub(lambda m: f"{'19' if int(m[1]) > 50 else '20'}{m[1]}-{m[2]}", stem, count=1))
    if r.issue is None and (m := re.match(r"develop-(\d+)", stem, re.I)):
        r.issue = str(int(m[1]))
    return r


def crawl_va(site):
    for folder, name in VA.items():
        # The trailing slash matters for the relative links.
        for href, _ in site.get(folder + "/").links():
            p = site.path_of(href, folder + "/")
            if p and FILE_RE.search(p) and p.startswith(folder + "/"):
                yield Entry(p, name, va_read(_stem(p)))


# ---------- bitsavers.org ----------

def crawl_bitsavers(site):
    """One text file lists everything: 'date time folder/file'."""
    for line in site.get("magazines/IndexByDate.txt").text.splitlines():
        path = line.split(None, 2)[-1] if line.count(" ") >= 2 else ""
        parts = path.split("/")
        if len(parts) < 2 or not FILE_RE.search(path) or re.search(r"index|articles", "/".join(parts[1:]), re.I):
            continue
        yield Entry(f"magazines/{path}", parts[0].replace("_", " "), read(_stem(path)))


# ---------- pixsoriginadventures.co.uk: PC Zone, PC Review ----------

def crawl_pix(site):
    root = "PCZone/"
    for href, _ in site.get(root).links():
        d = site.path_of(href, root)
        if not d or not d.startswith(root) or d == root or not d.endswith("/") or "Extras" in d:
            continue
        for href2, _ in site.get(d).links():
            p = site.path_of(href2, d)
            if p and p.startswith(d) and FILE_RE.search(p):
                r = read(_stem(p))
                yield Entry(p, pretty(_stem(p)[:r.start]), r)


# ---------- msxcomputermagazine.nl (Dutch) ----------

MSX_NAMES = {"mcm": "MSX Computer Magazine", "msxdos": "MS(X)DOS Computer Magazine",
             "mccm": "MSX Computer & Club Magazine", "mccw": "MSX Computer & Club Webmagazine"}


def crawl_msx(site):
    """The home page has 'nr. 3 – jul/aug 1985'; the PDF is on the issue's own page."""
    for href, text in site.get("").links():
        p = site.path_of(href) or ""
        m = re.fullmatch(r"archief/([a-z]+)-\w+/", p)
        if not m or m[1] not in MSX_NAMES or not text.startswith("nr."):
            continue
        pdf = next((q for h, _ in site.get(p).links() if (q := site.path_of(h, p)) and q.endswith(".pdf")), None)
        if pdf:
            yield Entry(pdf, MSX_NAMES[m[1]], read(text), "Dutch")


# ---------- retromags.com: shown only, downloads are for members ----------

RM_SKIP_RE = re.compile(r"strategy-guide|players-guide|official-guide|hint-book|cheat", re.I)
RM_FOREIGN_RE = re.compile(r"\b(?:german|germany|france|french|japan|japanese|brazil|brasil|spain|argentina|russia|finland)\b",
                           re.I)


def rm_entry(path: str) -> Entry | None:
    """'files/file/9336-psm3-issue-154-july-2012/'"""
    m = re.fullmatch(r"files/file/\d+-(.+?)/?", path)
    if not m or RM_SKIP_RE.search(m[1]):
        return None
    text = m[1].replace("-", " ")
    # 'julyaugust': the site drops the slash
    text = re.sub(r"\b(january|february|march|april|may|june|july|august|september|october|november)"
                  r"(?=(?:february|march|april|may|june|july|august|september|october|november|december)\b)", r"\1 ", text)
    if RM_FOREIGN_RE.search(text):
        return None
    r = read(text)
    name = pretty(text[:r.start])
    if r.issue is None and (n := re.fullmatch(r"(.*\D) (\d{2,4})", name)):   # 'cd rom today 006 may 1994'
        name, r.issue = n[1], str(int(n[2]))
    return Entry(path, " ".join(w.upper() if len(w) < 4 and w not in ("the", "of", "and", "for", "fun", "pro", "one", "in")
                                else w.capitalize() for w in name.split()), r, None)


def crawl_retromags(site):
    files = sorted(set(re.findall(r"file=(sitemap_content_downloads_File\w*)", site.get("sitemap.php").text)))
    for f in files:
        for loc in re.findall(r"<loc>([^<]+)</loc>", site.get("sitemap.php", f"file={f}").text):
            p = site.path_of(loc)
            if p and (e := rm_entry(p)):
                yield e


# ---------- help for the sites below ----------

_YYMM_RE = re.compile(r"(?<!\d)([5-9]\d|0\d)(0[1-9]|1[0-2])(?!\d)")
_GLUED_RE = re.compile(r"(?<=[a-z])(?=v(?:ol)?\d{1,3}[\s_\-]*(?:n|no|i)\d)", re.I)
_GLUED_MONTH_RE = re.compile(r"(?<=\d)(?=(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*[\s_\-]*\d{2})", re.I)


def _text(s: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]*>", " ", s))).strip()


def _full_year(yy: str) -> int:
    return int(yy) + (1900 if int(yy) >= 50 else 2000)


def dir_read(stem: str, yymm: bool = False) -> Read:
    """File names in open folders: 'softalkv1n01sep1980', '2600_1-10', 'mp8402' (yymm)."""
    stem = re.sub(r"v(\d)[#_](\d+)", r"v\1 n\2", stem, flags=re.I)      # 'hcmv4#5', 'Asgard_v2_2'
    stem = re.sub(r"(?<=[a-z])v(\d) n(\d)", r" v\1 n\2", stem, flags=re.I)
    t = _GLUED_MONTH_RE.sub(" ", _GLUED_RE.sub(" ", stem))
    r = read(t)
    if yymm and r.year is None and (m := _YYMM_RE.search(t)):
        r.year, r.month = _full_year(m[1]), int(m[2])
        if r.issue and int(r.issue) == int(m[0]):
            r.issue = None
    if r.year is None and (m := re.search(r"(?<!\d)([789]\d)-(0[1-9]|1[0-2])$", t)):     # 'inCider 84-04'
        return Read(None, None, _full_year(m[1]), int(m[2]), None, m.start())
    if yymm and r.year is None and (m := re.search(r"(?<!\d)(0[1-9]|1[0-2])([789]\d)$", t)):     # 'Cursor 0585'
        return Read(None, None, _full_year(m[2]), int(m[1]), None, m.start())
    if r.issue is None and r.month is None:
        if m := re.search(r"(?<!\d)(\d{1,2})[-.](\d{1,2})$", t):     # volume-number
            r.volume, r.issue, r.start = int(m[1]), str(int(m[2])), min(r.start, m.start())
        elif (m := re.search(r"(?:^|[\s_\-])0*(\d{1,3})$", t)) and int(m[1]):
            r.issue, r.start = m[1], min(r.start, m.start())
    return r


def crawl_dirs(site, root: str, names: dict, skip, depth: int = 2, yymm: bool = False):
    """Plain folder listings: every folder in `root` is a magazine."""
    todo, seen = [(root, 0)], {root}
    while todo:
        path, level = todo.pop(0)
        try:
            page = site.get(path)
        except urllib.error.HTTPError as e:
            if level == 0 or e.code not in (403, 404):
                raise
            continue
        for href, _ in page.links():
            p = site.path_of(href, path) if not href.startswith("?") else None
            if not p or p in seen or not p.startswith(path) or skip.search(p[len(root):]):
                continue
            seen.add(p)
            if p.endswith("/"):
                if level < depth:
                    todo.append((p, level + 1))
            elif level and FILE_RE.search(p):
                folder = p[len(root):].split("/")[0]
                yield Entry(p, names.get(folder) or pretty(folder), dir_read(_stem(p), yymm))


# ---------- usmodernist.org: architecture ----------

def um_read(stem: str, text: str) -> Read:
    """'AR-1891-07-09' is July-September; only 'Jul 9' as link text makes the last number a day."""
    m = re.search(r"((?:18|19|20)\d\d)-(0[1-9]|1[0-2])(?:-(\d\d))?(?!\d)", stem)
    if not m:
        return read(stem)
    day = int(m[3]) if m[3] and re.search(rf"[a-z]\.?\s*0?{int(m[3])}(?!\d)", text, re.I) else None
    return Read(None, None, int(m[1]), int(m[2]), day, m.start())


# Newsletters by e-mail, and magazines in French, Spanish and Japanese.
UM_SKIP_RE = re.compile(r"^(?:ArchNewsNow|USModernist)|L.Architecture d.Aujourd|^Arquitectura|^Space Design$", re.I)


def um_name(title: str) -> str:
    """'Horizon Magazine Archive, 1959–1988 | USModernist Library'"""
    name = re.sub(r",\s*\d{4}\s*[–-]\s*\d{4}$", "", title.split(" | ")[0])
    name = re.sub(r"\s+Archives?$", "", name)
    return re.sub(r"\s+Magazine$|\s+\((?:AJ|ID)\)$", "", name, flags=re.I)


# Magazines that changed their name, on one page of the site: file prefix, first month, name from then on.
UM_RENAMED = (("AA/AA-", 0, "Arts & Architecture"), ("PA/PA-", 0, "Progressive Architecture"),
              ("PA/PANR-", 0, "Progressive Architecture News Report"), ("AJ/AIARAD-", 0, "AIA Research & Design"),
              ("AJ/A-", 0, "Architecture (AIA)"), ("AJ/A-", 200610, "Architect (AIA)"))


def um_renamed(path: str, name: str, r: Read) -> str:
    for prefix, since, new in UM_RENAMED:
        if path.startswith(prefix) and (r.year or 0) * 100 + (r.month or 0) >= since:
            name = new
    return name


def crawl_um(site):
    pages = dict.fromkeys(p for h, _ in site.get("library.htm").links()
                          if (p := site.path_of(h, "library.htm")) and re.fullmatch(r"index-\w+\.htm", p))
    for path in pages:
        try:
            page = site.get(path)
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
            continue
        title = re.search(r"<title>(.*?)</title>", page.text, re.S | re.I)
        name = um_name(_text(title[1])) if title else ""
        if UM_SKIP_RE.search(name):
            continue
        for href, text in page.links():
            p = site.path_of(href, path)
            if p and FILE_RE.search(p):
                r = um_read(_stem(p), text)
                yield Entry(p, um_renamed(p, name, r), r)


# ---------- luminist.org: science fiction, pulps, counterculture ----------

LUM_FILES = "https://s3.us-west-1.wasabisys.com/luminist"
LUM_PAGES = ("SF/", "PU/", "PR/", "OC/", "FZ/", "FZ/SP.htm")     # not CB: comic books


LUM_TAIL_RE = re.compile(rf"[\s,]*(?:(?:#|\bNo\.?\s|\bVol\.?\s|\bIssue\s)\s*\d.*|,\s*(?:{MONTH_ALT})\b.*|,\s*[^,]*\d[^,]*)$", re.I)


def lum_entries(text: str):
    """The cover's description has the name: 'Air Wonder Stories, July 1929' for AWS_1929_07."""
    names = {}
    for tag in re.findall(r"<img\b[^>]*>", text, re.I):
        alt, src = re.search(r'alt="([^"]*)"', tag, re.I), re.search(r'src="[^"]*/([^/"]+)_(?:18|19|20)\d\d[^/"]*"', tag, re.I)
        if alt and src:
            name = LUM_TAIL_RE.sub("", _text(alt[1])).rstrip(" ,")
            if name:
                names.setdefault(src[1], Counter())[name] += 1
    for p in dict.fromkeys(re.findall(rf'href="{re.escape(LUM_FILES)}/([^"]+\.pdf)"', text, re.I)):
        p = urllib.parse.unquote(html.unescape(p))
        if m := re.fullmatch(r"(.+?)_((?:18|19|20)\d\d)(?:_(.+))?", _stem(p)):
            rest = m[3] or ""
            r = Read(year=int(m[2]))
            if d := re.match(r"(0[1-9]|1[0-2])(?:_([0-3]\d))?(?!\d)", rest):
                r.month, r.day = int(d[1]), int(d[2]) if d[2] else None
            elif d := re.fullmatch(r"([1-4])", rest):       # quarter
                r.month = int(d[1]) * 3
            if n := re.search(r"(?:^|_)v0*(\d+)", rest, re.I):
                r.volume = int(n[1])
            if n := re.search(r"n0*(\d+)", rest, re.I):
                r.issue = n[1]
            if m[1] in names:
                yield Entry(p, names[m[1]].most_common(1)[0][0], r)


def crawl_lum(site):
    for path in LUM_PAGES:
        yield from lum_entries(site.get("archives/" + path).text)


# ---------- atarimania.com ----------

def crawl_am(site):
    ids = dict.fromkeys(p for h, _ in site.get("magazines").links()
                        if (p := site.path_of(h)) and re.fullmatch(r"magazines/\d+", p))
    for path in ids:
        text = site.get(path).text
        name = _text(re.search(r"<h1[^>]*>(.*?)</h1>", text, re.S)[1])
        if AM_FOREIGN_RE.search(name):
            continue
        for li in re.findall(r"<li\b.*?</li>", text, re.S):
            labels = [_text(x) for x in re.findall(r"<p\b[^>]*>(.*?)</p>", li, re.S)]
            pdf = re.search(r'href="([^"]+\.pdf)"', li)
            if pdf and (p := site.path_of(html.unescape(pdf[1]))):
                yield Entry(p, name, read(" ".join(labels)))


AM_FOREIGN_RE = re.compile(r"^(?:Atari Magazin|ST Computer|TOS|STandard)$|MundoAtari|Bolet[ií]n|C[ée]nacle", re.I)     # German, Spanish, French


# ---------- fanac.org: science fiction fanzines ----------

FANAC_ROW_RE = re.compile(r"<tr\b[^>]*>(.*?)(?=</?tr\b|</table)", re.S | re.I)
FANAC_ENGLISH_RE = re.compile(r"\b(?:US|USA|UK|England|Scotland|Wales|Ireland|Canada|Australia|New Zealand)\b")

# a long run split over folders: "MT VOID #2 -1990-1997", "MT VOID #1-Pre 1990"
FANAC_PART_RE = re.compile(r"\s*(?:#\d+\s*)?-\s*(?:Pre\s*|\d{4}\s*-\s*)\d{4}$", re.I)


def fanac_entries(site, path: str, text: str):
    def part(tag):
        m = re.search(rf"<!--{tag}-->(.*?)<!--{tag}-->", text, re.S)
        return _text(m[1]) if m else ""
    name, head = FANAC_PART_RE.sub("", part("name")), []
    mixed = re.search(r"maybe_more|one_shots", path, re.I)      # folders with single issues of many fanzines
    language = "English" if FANAC_ENGLISH_RE.search(part("loc")) else None
    for row in FANAC_ROW_RE.findall(text):
        if re.search(r"<th\b", row, re.I):
            head = [_text(c).lower() for c in re.split(r"<th\b[^>]*>", row, flags=re.I)[1:]]
            continue
        cells = re.split(r"<td\b[^>]*>", row, flags=re.I)[1:]
        link = re.search(r"href\s*=\s*\"([^\"]+\.pdf)\"", cells[0], re.I) if cells else None
        p = site.path_of(html.unescape(link[1]), path) if link else None
        if not p:
            continue
        label = _text(cells[0])
        col = dict(zip(head, (_text(c) for c in cells)))
        date = " ".join(x for x in (col.get("month"), col.get("year")) if x)
        r, own = read(date), dir_read(label)
        number = lambda *keys: next((m[1] for k in keys if (m := re.fullmatch(r"0*(\d{1,4})[a-z]?", col.get(k, "")))), None)
        r.volume = int(number("vol", "volume") or 0) or own.volume
        r.issue = number("whole") or number("number", "num", "no") or own.issue
        yield Entry(p, pretty(label[:own.start]).strip("()") if mixed else name, r, language)


def crawl_fanac(site):
    root = "fanzines/"
    index = root + "Classic_Fanzines.html"
    dirs = dict.fromkeys(p for h, _ in site.get(index).links()
                         if (p := site.path_of(h, index)) and re.fullmatch(r"fanzines/[^/]{2,}/", p))
    for d in dirs:
        try:
            page = site.get(d)
        except urllib.error.HTTPError as e:
            if e.code not in (403, 404):
                raise
            continue
        yield from fanac_entries(site, d, page.text)


# ---------- open folders: Color Computer Archive, Asimov mirror, WHTech, VTDA ----------

CCA_SKIP_RE = re.compile(r"\(fr\)|coco-ads|database|on disk|on tape|t&d software|rainbow books|rainbow, the (?:-|\()|chromasette"
                         r"|compute \(clean\)|best of|index|letter\.", re.I)
CCA_NAMES = {"Undercolor": "UnderColor", "Micro-80": "Micro-80", "Info CoCoNut (Dutch)": "Info CoCoNut",
             "PGDM (Retro Rick)": "PGDM", "Compute": "Compute!", "Hot Coco (OCR)": "Hot Coco"}


def crawl_cca(site):
    for e in crawl_dirs(site, "repo/Documents/Magazines/", CCA_NAMES, CCA_SKIP_RE):
        if "(Dutch)" in e.ident:
            e.language = "Dutch"
        e.name = re.sub(r"\bOS 9\b", "OS-9", re.sub(r"\bTRS 80\b", "TRS-80", re.sub(r"^(.*), The$", r"The \1", e.name)))
        if m := re.search(r"/OS9NL (\d\d) (\d\d)\.", e.ident):       # year and month
            e.read = Read(year=1900 + int(m[1]), month=int(m[2]))
        if e.read.year and e.read.year < 1900:      # 'September 1891' for 1981
            e.read.year = None
        yield e


APPLE_ROOT = "ftp.apple.asimov.net/documentation/magazines/"
APPLE_SKIP_RE = re.compile(r"pomme|tremplin|poms/|misc/|microzine|index", re.I)
APPLE_NAMES = {"300_baud": "300 Baud", "aplus": "A+", "apple2000": "Apple2000", "apple_orchard": "Apple Orchard",
               "apple_user": "Apple User", "basug": "BASUG", "compute": "Compute!", "computer_gaming_world":
               "Computer Gaming World", "hardcore_computing": "Hardcore Computing", "hardcore_computist":
               "Hardcore Computist", "II_computing": "II Computing", "incider": "inCider", "juiced_gs": "Juiced.GS",
               "gsplus": "GS+", "rnaug": "RNAUG", "washington_apple_journal": "Washington Apple Pi Journal"}


def crawl_apple(site):
    for e in crawl_dirs(site, APPLE_ROOT, APPLE_NAMES, APPLE_SKIP_RE):
        if e.name.islower():
            e.name = e.name.title()
        e.read.day = None       # '1984_0506' is May/June
        yield e


# Computer Shopper, Compute! and the like are only the TI articles cut out of them.
WHT_SKIP_RE = re.compile(r"computershopper|compute!|computermonthly|family computing|newsweek|interface age|byte magazine|avertisements|advertisements|program exchange|unofficial|best_?of|parco|mc microcomputer|micro&personal"
                         r"|papersoft|ti99 newsoft|radio/|index", re.I)
WHT_NAMES = {"99er": "99er Home Computer Magazine", "micropendium": "MICROpendium", "smartprogrammer": "The Smart Programmer",
             "ryte data": "RyteData", "enthusiast99": "Enthusiast 99", "AsgardNews": "Asgard News", "HomeComputerDigest":
             "Home Computer Digest", "corcomp cursor": "CorComp Cursor", "CorcompCursor": "CorComp Cursor",
             "call myarc": "Call Myarc", "TurtleNews": "Turtle News", "IUG": "International 99/4 Users Group Newsletter"}


def crawl_wht(site):
    yield from crawl_dirs(site, "magazines/", WHT_NAMES, WHT_SKIP_RE, yymm=True)


VTDA_SKIP_RE = re.compile(r"64er|BBS/|FIDONEWS|Loadstar|US_Gov|CDROMSource|Nova_Eletronica|[^\x00-\x7f]|index", re.I)
VTDA_NAMES = {"BSTJ": "Bell System Technical Journal", "AmazingComputing": "Amazing Computing", "AnticMagazine": "Antic",
              "AtariUser": "Atari User", "Byte": "BYTE", "ComputerDecisions": "Computer Decisions",
              "ComputerGamingWorld": "Computer Gaming World", "HP_Journal": "Hewlett-Packard Journal",
              "ICLTechnicalJournal": "ICL Technical Journal", "LongLines": "Long Lines", "MICRO_6502Journal": "MICRO: The 6502 Journal",
              "MicroCornucopia": "Micro Cornucopia", "TelecomManager": "Telecom Manager",
              "EugenePCjrClub": "Eugene PCjr Club Newsletter", "NSA_Cryptolog": "Cryptolog (NSA)",
              "MarketingTreasures": "Marketing Treasures", "InformationDisplay_SIDJournal": "Information Display",
              "Tadem_Systems_Review": "Tandem Systems Review", "MicropolisUserGroup": "Micropolis Users Group",
              "Electronic_Games(Reese)": "Electronic Games", "Electronic_Games(Decker)": "Electronic Games",
              "WNIB97.1FM": "WNIB Program Guide", "WUTechReview": "Western Union Technical Review",
              "MemphisAmigaGroup": "Memphis Amiga Group", "ComputerManager": "Computer Manager", "CSCReport": "CSC Report"}
VTDA_PARTS_RE = re.compile(r"xref|Author_List|_pp\d+", re.I)       # indexes, single articles


def vtda_date(stem: str, r: Read) -> Read:
    """'..._V3N2_Aug87', '..._V9N3_Summer93', 'Joystik_Vol1-5_83-Apr', 'MICRO_Vol41-10_81' (issue 41)."""
    if m := re.fullmatch(r"MICRO_Vol(\d+)-(\d\d?)_(\d\d)", stem):
        return Read(str(int(m[1])), None, _full_year(m[3]), int(m[2]), None, r.start)
    if r.year is None:
        if m := re.search(r"([A-Z][a-z]{2,8})(\d\d)(?:_V\d+N\d+)?$", stem):
            d = read(f"{m[1]} {_full_year(m[2])}")
        elif m := re.search(r"_(\d\d)-([A-Z][a-z]{2})(?![a-z])", stem):
            d = read(f"{m[2]} {_full_year(m[1])}")
        else:
            return r
        if d.month:
            r.year, r.month = d.year, d.month
    return r


def crawl_vtda(site):
    for e in crawl_dirs(site, "pubs/", VTDA_NAMES, VTDA_SKIP_RE, depth=1):
        if not VTDA_PARTS_RE.search(e.ident):
            yield Entry(e.ident, e.name, vtda_date(_stem(e.ident), e.read), e.language)


# ---------- 1000bit.it: old computer magazines ----------

# Its own names; the others there are Italian or Spanish.
BIT_NAMES = dict.fromkeys((
    "68 Micro Journal", "80 Micro", "A+", "Antic", "Apple User", "Apple2000", "Bits & Bytes", "Byte", "Call A.P.P.L.E.",
    "Compute II", "Compute!", "Computers & Electronics", "Computing Today", "Creative Computing", "Digital Technical Journal",
    "Dr.Dobb's Journal", "Electronic Games", "Home Computer Magazine", "Kilobaud", "MacUser", "MicroSystems", "Nibble",
    "OnThree", "Personal Computer News", "Personal Computer World", "Personal Computing", "Popular Electronics",
    "Popular Science", "Practical Computing", "QL User", "RUN", "Scientific American", "ZX Computing"))
BIT_NAMES.update({
    "Compute! Gazzette": "Compute!'s Gazette", "HP Journal": "Hewlett-Packard Journal", "Incider": "inCider",
    "MacWorld": "Macworld", "Measure (HP)": "Measure", "PC Magazine (USA)": "PC Magazine", "RedHat Magazine":
    "Red Hat Magazine", "Sinclair User Magazine": "Sinclair User", "Softtalk": "Softalk", "Your computer": "Your Computer",
    "Sync - The magazine for Sinclair ZX80 users": "Sync", "ROM Computer application for living": "ROM",
    "The Hewlett-Packard Personal Calculator Digest": "Hewlett-Packard Personal Calculator Digest"})


def crawl_bit(site):
    root = "support/riviste/"
    for href, text in site.get(root + "testate.asp").links():
        m = re.fullmatch(r"rivista\.asp\?id=(\d+)", href)
        if not m or text not in BIT_NAMES:
            continue
        yield from bit_entries(BIT_NAMES[text] or text, site.get(root + "rivista.asp", f"id={m[1]}").text)


def bit_entries(name: str, text: str):
    """Per issue 'Data:1983/06/09', 'n. 013' and its files: the whole magazine, and articles cut out of it."""
    for block in text.split("Data:")[1:]:
        link = re.search(r"viewer\.html\?file=([^\"#&]+)[^>]*>\s*Mag(?:a)?zine\b", block, re.I)
        p = urllib.parse.unquote(link[1]).lstrip("/") if link else ""
        if not FILE_RE.search(p):
            continue
        r = dir_read(_stem(p))
        num = re.search(r"n\.\s*([^<&]+)", block[:200])
        if r.issue is None and num and not re.match(r"(?:18|19|20)\d\d", num[1]):
            n = dir_read(num[1].strip())
            r.issue, r.volume = n.issue, n.volume
        if d := re.match(r"\s*(\d{4})(?:/(0[1-9]|1[0-2])(?:/(\d\d))?)?(?!\d)", block):
            year = int(d[1]) + (100 if d[1] < "1900" else 0)    # '1889/03' for 1989
            r.year, r.month, r.day = year, int(d[2]) if d[2] else None, int(d[3]) if d[3] else None
        yield Entry(p, name, r)


# ---------- militairespectator.nl (Dutch) ----------

def crawl_ms(site):
    """Every issue since 1832, twelve on a page."""
    for n in range(1000):
        text = site.get("uitgaven", f"page={n}").text
        for row in text.split('class="views-row"')[1:]:
            pdf = [h for h in re.findall(r'href="([^"]+\.pdf)"', row, re.I)
                   if not re.search(r"inhoudsopga|register|bijlage|/\d{4}-\d{4}-\d\d-\d{4}\.pdf$", h, re.I)]     # the last: registers too
            date = re.search(r'datetime="(\d{4})-(\d\d)-(\d\d)', row)
            num = re.search(r"Nummer:\s*(\d+)", row)
            if pdf and date and (p := site.path_of(html.unescape(pdf[-1]))):
                year, month = int(date[1]), int(date[2])
                if month == 1 and year > 1900 and num and 1 < int(num[1]) <= 12:    # only the year is right there
                    month = int(num[1])
                file = re.search(r"(\d{4})-0?(\d+)\.pdf$", p)
                if file and num and file.groups() == (date[1], num[1]) and 1884 < year != 1945 and int(num[1]) <= 12:
                    month = int(num[1])         # number = month, except in 1945, which started in October
                yield Entry(p, "Militaire Spectator", Read(num and num[1], None, year, month), "Dutch")
        if 'rel="next"' not in text:
            return


# ---------- onzeluchtmacht.nl (Dutch) ----------

def ol_entry(site, url: str, title: str) -> Entry | None:
    p = site.path_of(url)
    m = (re.search(r"OL[ -]Magazine[ -]#(\d)[ -](20\d\d)", title)
         or re.search(r"\bOL[ _](?P<n>\d)-(?P<y>20\d\d)(?! cover)", title))
    if m:
        n, y = m[1], int(m[2])
    elif m := re.search(r"\bOL_0?(\d)(\d\d)_Web", title, re.I):
        n, y = m[1], 2000 + int(m[2])
    elif m := re.fullmatch(r"(?:OL)?([12]\d)0(\d)", title):
        n, y = m[2], 2000 + int(m[1])
    else:
        return None
    return Entry(p, "Onze Luchtmacht", Read(n, None, y), "Dutch") if p else None


def crawl_ol(site):
    for n in range(1, 20):
        try:
            text = site.get("wp-json/wp/v2/media", f"mime_type=application/pdf&per_page=100&page={n}").text
        except urllib.error.HTTPError as e:
            if e.code == 400 and n > 1:     # past the last page
                return
            raise
        found = json.loads(text)
        for f in found:
            if e := ol_entry(site, f["source_url"], _text(f["title"]["rendered"])):
                yield e
        if len(found) < 100:
            return


# ---------- hparchive.com: Hewlett-Packard Journal ----------

def crawl_hp(site):
    """Rows of volume, number, month and a link."""
    for row in re.findall(r"<tr\b.*?</tr>", site.get("hp_journals").text, re.S | re.I):
        pdf = re.search(r'href="([^"]*/HPJ-(\d{4})-(\d\d)[^"/]*\.pdf)"', row, re.I)
        if pdf and (p := site.path_of(pdf[1])):
            nums = [_text(c) for c in re.findall(r"<td\b[^>]*>(.*?)</td>", row, re.S | re.I)][:2]
            vol, no = [int(x) if x.isdigit() else None for x in (nums + ["", ""])[:2]]
            yield Entry(p, "Hewlett-Packard Journal", Read(str(no) if no else None, vol, int(pdf[2]), int(pdf[3])))


# ---------- tpug.ca: Toronto PET Users Group ----------

TPUG_NAMES = {"nl": "TPUG Newsletter", "tpugmag": "TPUG Magazine", "torpet": "The TORPET"}


def crawl_tpug(site):
    for href, text in site.get("archives/").links():
        p = site.path_of(href, "archives/") or ""
        m = re.match(r"tpug-media/(\w+)/", p)
        if m and m[1] in TPUG_NAMES and FILE_RE.search(p):
            yield Entry(p, TPUG_NAMES[m[1]], read(text))


# ---------- muzines.co.uk: shown only, issues are read on the site ----------

def crawl_mz(site):
    listing = site.get("mags").text
    for code, title in re.findall(r"<a href='/mags/([a-z]+)'><img[^>]*? title='((?:[^'>]|'(?=\w))*)'", listing):
        path = f"mags/{code}"
        for href, _ in site.get(path).links():
            p = site.path_of(href, path) or ""
            if m := re.fullmatch(rf"mags/{code}/(\d\d)/(\d\d)/\d+", p):
                month = int(m[2]) if 1 <= int(m[2]) <= 12 else None
                yield Entry(p, re.sub(r"\s*\([^)]*\)$", "", _text(title)), Read(year=_full_year(m[1]), month=month))


# ---------- sailplaneandgliding.co.uk: every British gliding magazine since 1930 ----------

SG_HOSTS = r"(?:(?:d1w8o7bvg4u42y|d4q3mclxn4qzu)\.cloudfront\.net|bga-sg-uploads\.s3\.amazonaws\.com)"     # idents start with the host
SG_NAMES = {"sailplane-gliding": "Sailplane & Gliding", "sailplane-glider": "Sailplane and Glider", "gliding": "Gliding",
            "soaring-pilot": "Soaring Pilot", "vgc-newsletter": "VGC Newsletter"}
SG_SKIP_RE = re.compile(r"\bindex\b|loose pages|championship|supplement|^pictures\b", re.I)


def crawl_sg(site):
    """The lists have the names; the address of the file is on the issue's own page."""
    for code, name in SG_NAMES.items():
        path, seen = f"archive/{code}", set()
        for n in range(1, 50):
            before = len(seen)
            text = site.get(path if n == 1 else f"{path}/page/{n}").text
            for href, label in re.findall(r'<a href="([^"]*/archive-item/[^"]*)">.*?<p class="title">(.*?)</p>', text, re.S):
                p, label = site.path_of(html.unescape(href)), _text(label)
                if not p or p in seen or SG_SKIP_RE.search(label):
                    continue
                seen.add(p)
                try:
                    page = site.get(p).text
                except urllib.error.HTTPError as e:
                    if e.code != 404:
                        raise
                    continue
                if pdf := re.search(rf'href="https://({SG_HOSTS}/[^"]+\.pdf)"', page, re.I):
                    yield Entry(urllib.parse.unquote(html.unescape(pdf[1])), name, read(re.sub(r"[\s-]*pdf$", "", label)))
            if len(seen) == before or not re.search(rf"{path}/page/{n + 1}\b", text):
                break       # there is always a next page, with the same list again


# ---------- magazine.glidingaustralia.org ----------

def crawl_ga(site):
    """One page; the file names have the number: 'GA-77a.pdf', 'GlidingAustralia_issue_2.pdf'."""
    for href, _ in site.get("past-issues").links():
        p = site.path_of(href, "past-issues") or ""
        if m := re.fullmatch(r"mag/(?:GA|GlidingAustralia[-_]issue)[-_a-z]*?(\d{1,3})(?!\d)[^/]*\.pdf", p, re.I):
            yield Entry(p, "Gliding Australia", Read(m[1]))


# ---------- telecomerfgoed.nl: Studieblad PTT (Dutch) ----------

def crawl_ptt(site):
    """A page per year, with links such as '?download=57:1946-01'."""
    root = "index.php/publicaties/6-studieblad-ptt"
    years = dict.fromkeys(p for h, _ in site.get(root).links() if (p := site.path_of(h, root)) and p.startswith(root + "/"))
    for path in years:
        for href, text in site.get(path).links():
            query = urllib.parse.urlsplit(href).query
            if query.startswith("download=") and FILE_RE.search(text) and "middenblad" not in text.lower():
                r = read(FILE_RE.sub("", text))
                r.day = None        # '1997 06 07' is June/July
                yield Entry(f"{path}?{urllib.parse.unquote(query)}", "Studieblad PTT", r, "Dutch")


# ---------- help for the simple sites below: one page with links to the issues ----------

_DAY_FIRST_RE = re.compile(rf"(?<!\d)([0-3]?\d)\s+({MONTH_ALT})\b\.?,?\s+((?:18|19|20)\d\d)(?!\d)", re.I)


def files_on(site, page):
    """(path, longest link text) of every file linked on a page."""
    found = {}
    for href, text in page.links():
        p = site.path_of(href, page.path)
        if p and FILE_RE.search(p):
            found[p] = max(found.get(p, ""), text, key=len)
    return found.items()


# ---------- messenger.eso.org: The Messenger (astronomy) ----------

def crawl_eso(site):
    """A page per issue; the files are on www.eso.org: 'archive/no.194-mar25/messenger-no194.pdf'."""
    last = max(int(n) for n in re.findall(r'href="/(\d+)/"', site.get("").text))
    for n in range(1, last + 2):        # the newest is on the home page only
        text = site.get(f"{n}/" if n <= last else "").text
        m = re.search(r'href="https://www\.eso\.org/([^"]+/no\.(\d+)-([a-z]{3})[a-z]*(\d\d)/messenger-no\2\.pdf)"', text)
        if m:
            yield Entry(m[1], "The Messenger (ESO)", Read(m[2], None, _full_year(m[4]), read(f"{m[3]} 2000").month))


# ---------- slac.stanford.edu: Beam Line (physics) ----------

def crawl_slac(site):
    for p, text in files_on(site, site.get("pubs/beamline/pastissues.html")):
        yield Entry(p, "Beam Line", read(text.split(" -- ")[0]))        # 'Fall 1997, Vol. 27, No. 3 -- Cosmology'


# ---------- pyth.eu: Pythagoras (Dutch, mathematics for schools) ----------

def crawl_pyth(site):
    """'Pyth55-1.pdf'; volume 1 is 1961-1962, and only the first two issues come out before New Year."""
    for p, _ in files_on(site, site.get("pythagoras-archief")):
        if m := re.fullmatch(r"Pyth(\d\d)-(\d)\d?", _stem(p)):       # 34-56 is a double issue
            volume, issue = int(m[1]), int(m[2])
            yield Entry(p, "Pythagoras", Read(str(issue), volume, 1960 + volume + (issue > 2)), "Dutch")


# ---------- lvzc.be: Ligablad (Dutch, gliding in Flanders) ----------

def crawl_lvzc(site):
    path, seen = "index.php/ligablad", set()
    for start in range(0, 1000, 20):
        page, before = site.get(path, f"limit=20&limitstart={start}"), len(seen)
        for href, text in page.links():
            p = site.path_of(href, path) or ""
            m = re.search(r"ligablad\s+0*(\d+)\s*\(([^)]*)\)", text, re.I)
            if m and p.endswith("/file") and p not in seen:
                seen.add(p)
                r = read(m[2])
                yield Entry(p, "Ligablad", Read(m[1], None, r.year, r.month), "Dutch")
        if len(seen) == before:
            return


# ---------- pclosmag.com: The PCLinuxOS Magazine ----------

def crawl_pclos(site):
    for y, m in dict.fromkeys(re.findall(r"download\.php\?f=(\d{4})-(\d\d)\.pdf", site.get("pdf.html").text)):
        yield Entry(f"download.php?f={y}-{m}.pdf", "PCLinuxOS Magazine", Read(year=int(y), month=int(m)))


# ---------- cerncourier.com ----------

def crawl_cern(site):
    for p, _ in files_on(site, site.get("p/magazine/")):
        if m := re.match(r"CERNCourier(20\d\d)([A-Z][a-z]{2})", _stem(p)):
            yield Entry(p, "CERN Courier", read(f"{m[2]} {m[1]}"))


# ---------- journal.graflex.org ----------

def crawl_graflex(site):
    for p, _ in files_on(site, site.get("")):
        if m := re.fullmatch(r"journal-(\d{4})-0?(\d)", _stem(p)):
            yield Entry(p, "Graflex Journal", Read(m[2], None, int(m[1])))


# ---------- apple3.org: Apple III magazines ----------

A3_NAMES = {"Apple III Dimensions": "Apple III Dimensions", "OnThree": "OnThree", "OAG": "Open Apple Gazette"}


def crawl_a3(site):
    for p, _ in files_on(site, site.get("iiimagazines.html")):
        if m := re.match(r"(.+?)[ _]v(\d+)n(\d+)", _stem(p), re.I):
            if m[1] in A3_NAMES:
                yield Entry(p, A3_NAMES[m[1]], Read(str(int(m[3])), int(m[2])))


# ---------- rcsoaringdigest.com: model gliders ----------

def crawl_rcsd(site):
    """A folder per year with 'RCSD-1990-01.pdf'; the same again in folder C is a smaller copy."""
    for href, _ in site.get("pdfs/").links():
        d = f"{(site.path_of(href, 'pdfs/') or '').rstrip('/')}/"
        if not re.fullmatch(r"pdfs/(?:new)?RCSD-\d{4}/", d):
            continue
        for p, _ in files_on(site, site.get(d)):
            if m := re.fullmatch(r"(?:new)?RCSD-(\d{4})-(\d\d)", _stem(p)):
                if p.count("/") == 2 and 1 <= int(m[2]) <= 12:
                    yield Entry(p, "RC Soaring Digest", Read(year=int(m[1]), month=int(m[2])))


# ---------- ninfinger.org: Model Rocketry ----------

def crawl_ninf(site):
    for p, text in files_on(site, site.get("rockets/ModelRocketry/ModelRocketry.html")):
        if m := re.match(r"Model_Rocketry_v0?(\d+)n0?(\d+)", _stem(p)):
            d = read(text)
            yield Entry(p, "Model Rocketry", Read(m[2], int(m[1]), d.year, d.month))


# ---------- vos.noaa.gov: Mariners Weather Log ----------

def mwl_date(path: str) -> Read | None:
    """'MWL/201804/201804.pdf', 'MWL/201304/MWL_0413.pdf', 'MWL/dec_11/MWL_1211.pdf', 'MWL/aug1999.pdf'."""
    if m := re.match(r"MWL/(\d{4})(\d\d)/", path):
        return Read(year=int(m[1]), month=int(m[2]))
    if m := re.search(r"MWL_(\d\d)(\d\d)$", _stem(path)):
        return Read(year=_full_year(m[2]), month=int(m[1]))
    if m := re.match(r"MWL/([a-z]{3})[a-z]*_?(\d{4})\.pdf", path):
        return read(f"{m[1]} {m[2]}")
    return None


def crawl_mwl(site):
    for p, _ in files_on(site, site.get("mwl.shtml")):
        if not p.endswith("_lr.pdf") and (r := mwl_date(p)):
            yield Entry(p, "Mariners Weather Log", r)


# ---------- nsta.org: Quantum (mathematics and physics) ----------

def crawl_quantum(site):
    """'<a href=…QuantumV1N1.pdf>Vol. 1 No. 1</a>: September/October 1990'"""
    text = site.get("quantum-magazine-math-and-science").text
    for file, v, n, rest in re.findall(r'href="https?://static\.nsta\.org/(pdfs/QuantumV(\d+)N(\d+)\.pdf)"[^>]*>.*?</a>([^<]*)', text):
        d = read(rest)
        yield Entry(file, "Quantum", Read(n, int(v), d.year, d.month))


# ---------- cs.arizona.edu: weaving and textiles ----------

WEAVE_SKIP_RE = re.compile(r"Kotiteollissus|Loom Music", re.I)      # Finnish; no issues


def crawl_weave(site):
    """A page per magazine, with 'Vol. 2, No. 2 (1918), 44 pages. Posted …' in front of every link."""
    root = "patterns/weaving/"
    listing = site.get(root + "periodicals.html").text
    for file, name in dict(re.findall(r'HREF="(\w+\.html)">\s*<I>(.*?)</I>', listing, re.S | re.I)).items():
        name = re.sub(r"\s*\(\d+\)$", "", _text(name)).replace("Weavea", "Weaver")
        if WEAVE_SKIP_RE.search(name):
            continue
        try:
            text = site.get(root + file).text
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
            continue
        for label, href in re.findall(r'(.*?)<A\s+HREF="([^"]+\.pdf)"', text, re.S | re.I):
            label = _text(re.split(r"<HR>|</H\d>", label, flags=re.I)[-1])
            label = re.split(r"\bPosted\b|\d+ pages?\b", label)[0]
            if p := site.path_of(html.unescape(href), root + file):
                yield Entry(p, name, read(label))


# ---------- marxists.org: papers of the Trotskyist movement ----------

MIA_ROOT = "history/etol/newspape/"
MIA_SKIP_RE = re.compile(r"index|supplement|contents|pamphlet", re.I)
MIA_DEPTH = 2


def mia_read(path: str, text: str) -> Read:
    """'Vol. VI No. 1, 3 January 1942' for 'v06n01-jan-03-1942.pdf': the number from the text, the day from either."""
    r, f = read(text), dir_read(_stem(path).replace("-", " "))
    if m := _DAY_FIRST_RE.search(text):
        r.year, r.month, r.day = int(m[3]), read(f"{m[2]} {m[3]}").month, int(m[1])
    if not r.month and f.month and f.year in (r.year or f.year, None):
        r.year, r.month, r.day = f.year, f.month, f.day
    elif not r.day and (f.year, f.month) == (r.year, r.month):
        r.day = f.day
    if r.issue is None and f.issue:
        r.issue, r.volume = f.issue, r.volume or f.volume
    r.year = r.year or f.year
    if r.year and r.year < 1900:        # 'July 1888' for 1988: these papers are all from after 1900
        r.year += 100
    return r


def crawl_mia(site):
    listing = site.get(MIA_ROOT + "index.htm").text
    names = {}
    for href, name in re.findall(r'class="index"><a href="([^"#]+/index\.html?)"[^>]*>(.*?)</a>', listing, re.S):
        p = site.path_of(html.unescape(href), MIA_ROOT + "index.htm")
        if p:
            names.setdefault(p, re.sub(r"\s+GB$", "", _text(name)))
    for first, name in names.items():
        folder, todo, seen = first.rsplit("/", 1)[0] + "/", [(first, 0)], {first}
        while todo:
            path, depth = todo.pop(0)
            try:
                page = site.get(path)
            except urllib.error.HTTPError as e:
                if e.code not in (403, 404):
                    raise
                continue
            for p, text in files_on(site, page):
                if p.startswith(folder) and p not in seen and not MIA_SKIP_RE.search(_stem(p)):
                    seen.add(p)
                    yield Entry(p, name, mia_read(p, text))
            for href, _ in page.links():
                p = site.path_of(href, path)
                if p and depth < MIA_DEPTH and p.startswith(folder) and re.search(r"/index\d*\.html?$", p) and p not in seen:
                    seen.add(p)
                    todo.append((p, depth + 1))


# ---------- pulpmags.org ----------

def crawl_pulp(site):
    """robots.txt forbids /PDFs/; the issue pages link to /collections/pdf/ instead: 'adv19180818.pdf', 'ams19260400.pdf'."""
    listing = site.get("magazines.html").text
    for path, alt in dict(re.findall(r'href="(content/view/issues/[^"]+)"><img[^>]*\balt="([^"]*)"', listing)).items():
        try:
            page = site.get(path)
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
            continue
        for p, _ in files_on(site, page):
            if m := re.fullmatch(r"[a-z]+\d?_?((?:18|19)\d\d)(\d\d)(\d\d)?\w?", _stem(p)):
                month, day = int(m[2]), int(m[3] or 0)
                yield Entry(p, _text(alt), Read(year=int(m[1]), month=month if 1 <= month <= 12 else None, day=day or None))


# ---------- dutchbirding.nl: Dutch Birding (partly in Dutch) ----------

def crawl_db(site):
    issues = dict.fromkeys(re.findall(r'href="/(journal/\d+/\d+)"', site.get("journal").text))
    for path in issues:
        try:
            files = files_on(site, site.get(path))
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
            continue
        for p, _ in files:
            if m := re.fullmatch(r"DB_(\d{4})_(\d+)_(\d+)", _stem(p)):
                yield Entry(p, "Dutch Birding", Read(str(int(m[3])), int(m[2]), int(m[1])), "Dutch")


# ---------- calteches.library.caltech.edu: Engineering and Science ----------

def crawl_caltech(site):
    """A list per year; the PDF of the whole issue is on the issue's own page, next to those of its articles."""
    for href, text in list(site.get("view/year/").links()):
        year = site.path_of(href, "view/year/") or ""
        if not re.fullmatch(r"view/year/\d{4}\.html", year):
            continue
        for href2, title in site.get(year).links():
            path = site.path_of(href2, year) or ""
            m = re.fullmatch(r"(.+?),? Volume (\d+):(\d+)[^,]*,\s*(.+)", title)
            if not m or not re.fullmatch(r"\d+/", path):
                continue
            whole = [p for p, _ in files_on(site, site.get(path)) if re.match(r"ES\W?\d|ES_|CM", _stem(p))]
            if whole:
                d = read(m[4])
                yield Entry(whole[0], m[1], Read(m[3], int(m[2]), d.year or int(year[10:14]), d.month))


# ---------- ftp.pigwa.net: Atari magazines and newsletters ----------

PIGWA_ROOT = "stuff/collections/"
PIGWA_SKIP_RE = re.compile(r"^(?:Atari Club Magazin|Atari Magazin|Bajtek|CompuAtari|Flop|Happy Computer|L'Atarien|Microkids|Moje Atari"
                           r"|Mundo Atari|PRO\(C\)|RetroKomp|RETURN|Stak|Swiat|Turbo News|Video \('|1\. Atari Club|8-Bit Magazin"
                           r"|Atari Computer Team|Atari-Club Berlin|!other)|brochure|order_forms|index|catalog", re.I)
PIGWA_NAMES = {"ACE - Advanced Computer Entertainment": "ACE", "Analog": "ANALOG Computing",
               "Creative Computing Video & Arcade Games": "Creative Computing Video & Arcade Games",
               "Electronic Fun with Computers & Games - Computer Fun": "Electronic Fun with Computers & Games",
               "Electronic Games - Computer Entertainment": "Electronic Games", "IO": "I/O", "K Power": "K-Power",
               "JoyStik - How to Win at Video Games": "JoyStik", "Playboy Guide Electronic Entertainment":
               "Playboy Guide: Electronic Entertainment", "Video Games Player - Computer Games": "Video Games Player",
               "Atari Games - Atari Life": "Atari Life", "CompuClub - CompuClub News": "CompuClub News",
               "The New Zork Times - The Status Line": "The New Zork Times",
               "(The Gospel According to) St. Pong": "The Gospel According to St. Pong",
               "Atari Owners Club Bulletin - VCS Owners Club Bulletin": "Atari Owners Club Bulletin",
               "CGL (Activision) Fun Club News - Activision Software Club": "Activision Fun Club News"}


def crawl_pigwa(site):
    for folder in ("Atari magazines/", "Atari newsletters/"):
        for e in crawl_dirs(site, PIGWA_ROOT + folder, PIGWA_NAMES, PIGWA_SKIP_RE, depth=1):
            if e.name.startswith("Videogaming Illustrated"):
                e.name = "Videogaming Illustrated"
            if e.name == "Atari Koerier":
                e.language = "Dutch"
            if m := re.search(r"_([a-z]{3})[a-z]*(\d\d)$", _stem(e.ident)):       # 'electronic_games_mar82'
                d = read(f"{m[1]} {_full_year(m[2])}")
                if d.month:
                    e.read.year, e.read.month = d.year, d.month
            yield e


# ---------- retro-commodore.eu: shown only, robots.txt forbids the files ----------

def crawl_rc(site):
    """'Disk Issue 36 Jul 1992 · 228 pages'; most magazines there are Danish."""
    slugs = dict.fromkeys(re.findall(r"/(magazines/[^/<]+-(?:en|nl))<", site.get("sitemap.xml").text))
    for path in slugs:
        page = site.get(path)
        name = _text(re.search(r"<h1[^>]*>(.*?)</h1>", page.text, re.S)[1])
        for href, text in page.links():
            p = site.path_of(href, path) or ""
            if p.startswith(path + "/") and "No scan yet" not in text:
                label = re.sub(r"^.*?(?=\b(?:Issue|Vol|No)\b)", "", text.split("·")[0])
                yield Entry(p, name, read(label), "Dutch" if path.endswith("-nl") else "English")


# ---------- oud-utrecht.nl and oudede.nl: local history (Dutch) ----------

def crawl_ou(site):
    """'MOUT_1961-02.pdf' is the monthly of February 1961, 'TSOU-2013-01-LR.pdf' number 1 of 2013."""
    page = site.get("wat-doen-wij/publicaties/tijdschrift-oud-utrecht/jaargangen/190-oudere-jaargangen")
    for p, _ in files_on(site, page):
        if m := re.fullmatch(r"MOUT_(\d{4})-(\d\d)", _stem(p)):
            yield Entry(p, "Maandblad Oud-Utrecht", Read(year=int(m[1]), month=int(m[2]) if int(m[2]) <= 12 else None), "Dutch")
        elif m := re.fullmatch(r"TSOU-(\d{4})-(\d\d)-LR", _stem(p)):
            yield Entry(p, "Tijdschrift Oud-Utrecht", Read(str(int(m[2])), None, int(m[1])), "Dutch")


def crawl_ede(site):
    for p, _ in files_on(site, site.get("zandloper-archief/")):
        if m := re.fullmatch(r"De-Zandloper-(\d{4})-0?(\d)-?", _stem(p)):
            yield Entry(p, "De Zandloper", Read(m[2], None, int(m[1])), "Dutch")


# ---------- uschess.org: Chess Life and Chess Review, shown only ----------

def crawl_uscf(site):
    """robots.txt there: single issues may be indexed, but no automated mirroring and no '_All.pdf'. So no downloads."""
    for folder, name in (("CL-ALL/", "Chess Life"), ("CR-ALL/", "Chess Review")):
        root = f"CL-AND-CR-ALL/{folder}"
        for href, _ in site.get(root).links():
            d = site.path_of(href, root) or ""
            if not re.fullmatch(rf"{root}(?:CR)?\d{{4}}/", d):
                continue
            for p, _ in files_on(site, site.get(d)):
                if m := re.fullmatch(r"(?:C[RL]_?)?(\d{4})_(\d\d)(?:_\d+)?", _stem(p)):
                    if 1 <= int(m[2]) <= 12:
                        yield Entry(p, name, Read(year=int(m[1]), month=int(m[2])))


# ---------- britgo.org: British Go Journal ----------

def crawl_bgj(site):
    """The list has the dates ('BGJ 74</a> Spring 1989'), a page per issue the file; the newest have none yet."""
    for path, n, date in re.findall(r'href="/(bgj/bgj0*(\d+))">[^<]*</a>([^<]*)', site.get("bgj/bgj").text):
        for p, _ in files_on(site, site.get(path)):
            if re.fullmatch(rf"bgj0*{n}", _stem(p)):
                d = read(date)
                yield Entry(p, "British Go Journal", Read(n, None, d.year, d.month))


# ---------- sac.ca: free flight (gliding in Canada) ----------

def crawl_sac(site):
    """'ff1973-05.pdf' is number 5 of 1973; older ones have the month in the text: '1957 Mar - Apr free flight'."""
    for p, text in files_on(site, site.get("free-flight-magazine-2/")):
        if not re.search(r"free flight", text, re.I) or re.search(r"appendix", text, re.I):
            continue
        if m := re.match(r"(\d{4})\s*/\s*(\d)\b", text):
            yield Entry(p, "Free Flight", Read(m[2], None, int(m[1])))
        elif m := re.match(r"(\d{4})[\s\-]+([a-z]{3})", text, re.I):
            yield Entry(p, "Free Flight", Read(year=int(m[1]), month=read(f"{m[2]} {m[1]}").month))
        else:
            yield Entry(p, "Free Flight", read(text))


# ---------- bostonaudiosociety.org: The BAS Speaker ----------

def crawl_bas(site):
    """'BASS-04-1112-760809b.pdf' is volume 4 number 11/12 of August/September 1976; from volume 22 on it is month-year."""
    for p, _ in files_on(site, site.get("bas_speaker.htm")):
        if m := re.fullmatch(r"BASS-(\d\d)-(\d\d?)(?:\d\d)?[a-z]?(?:-(\d\d)(\d\d)(?:\d\d)?[a-z]*)?", _stem(p)):
            yy, mm = (m[4], m[3]) if int(m[1]) >= 22 else (m[3], m[4])
            yield Entry(p, "The BAS Speaker", Read(str(int(m[2])), int(m[1]) or None, _full_year(yy) if yy else None,
                                                   int(mm) if mm else None))


# ---------- pi4raz.nl: RAZzies (Dutch, amateur radio) ----------

def crawl_raz(site):
    for p, _ in files_on(site, site.get("razzies/")):
        if m := re.fullmatch(r"razzies(20\d\d)(\d\d)", _stem(p)):
            yield Entry(p, "RAZzies", Read(year=int(m[1]), month=int(m[2])), "Dutch")


# ---------- nss.org: L5 News (space settlement) ----------

def crawl_nss(site):
    todo, seen = ["l5-news/"], {"l5-news/"}
    while todo:
        page = site.get(todo.pop(0))
        for p, text in files_on(site, page):
            if m := re.search(r"L5-News-(\d{4})-(\d\d)", p, re.I):
                yield Entry(p, "L5 News", Read(year=int(m[1]), month=int(m[2])))
            elif text.startswith("L5 News"):
                yield Entry(p, "L5 News", read(text))
        for href, _ in page.links():
            p = site.path_of(href, page.path) or ""
            if re.fullmatch(r"l5-news-\d{4}s?/", p) and p not in seen:
                seen.add(p)
                todo.append(p)


# ---------- thekitesociety.org.uk and kitelife.com: kites ----------

def crawl_kites(site):
    for p, _ in files_on(site, site.get("Magazines/Magazine Links")):
        if m := re.fullmatch(r"K(\d+)", _stem(p)):
            yield Entry(p, "The Kiteflier", Read(m[1]))


KL_NAMES = {"kite-lines": "Kite Lines", "skq": "Stunt Kite Quarterly", "skn": "SportKite News"}


def crawl_kl(site):
    """A post per issue: '1993/12/01/kite-lines-vol-10-no-3-winter-1993/'."""
    root, posts = "magazine-archive/publications/", {}
    todo = [root + folder for folder in ("kite-lines/", "stunt-kite-quarterly/", "sportkite-news/")]
    for path in todo:       # grows with the next pages of each list
        for href, _ in site.get(path).links():
            p = site.path_of(href, path) or ""
            if m := re.fullmatch(r"\d{4}/\d\d/\d\d/(kite-lines|skq|skn)-(vol.+?)/", p):
                posts[p] = m
            elif re.fullmatch(rf"{root}[a-z\-]+/page/\d+/", p) and p not in todo:
                todo.append(p)
    for path, m in posts.items():
        # The first is the whole issue; the articles link to pages in the same file.
        for p, _ in list(files_on(site, site.get(path)))[:1]:
            yield Entry(p, KL_NAMES[m[1]], read(m[2].replace("-", " ")))


# ---------- ayrs.org: Amateur Yacht Research Society ----------

def crawl_ayrs(site):
    """'AYRS 083A.pdf'; the same number with '.all_A5' or page numbers behind it is another print layout or a part."""
    for p, _ in files_on(site, site.get("repository/")):
        if m := re.fullmatch(r"AYRS ?0*(\d+)[AB]?", _stem(p)):
            yield Entry(p, "AYRS Publications", Read(m[1]))


# ---------- soaringmuseum.org: National Soaring Museum Journal ----------

def crawl_nsm(site):
    """'2010 Vol.32 Ed. 2 (PDF; …)' or '1988-1989 Winter (PDF; …)', two cells before the link."""
    for label, href in re.findall(r'<td class="gridtable thisLeft">([^<]*?)\s*\(PDF;.*?href="([^"]+\.pdf)"', site.get("journal.php").text, re.S):
        p, year = site.path_of(html.unescape(href), "journal.php"), re.match(r"\d{4}", label)
        if not p or not year:
            continue
        r = Read(year=int(year[0]))
        if m := re.search(r"Vol\.\s*(\d+)\s+Ed\.\s*(\d+)", label):
            r.volume, r.issue = int(m[1]), m[2]
        elif m := re.search(r"(Spring|Summer|Fall|Winter)", label):
            r.month = read(f"{m[1]} {year[0]}").month
        yield Entry(p, "National Soaring Museum Journal", r)


# ---------- railwaypages.com: Upper Canada Railway Society ----------

UCRS_SKIP_RE = re.compile(r"index|bulletin|bull-|handbook|special|-lds-|remember|walker|^ucrs-\d{4}$", re.I)


def ucrs_entry(path: str) -> Entry | None:
    """'0095-december-1953-wpd', 'ucrs-300-71-jan-928', 'f4839001' (483, 1990-01), 'ucrs-2-1-77-jan-feb-456' (volume 2, number 1)."""
    stem = _stem(path)
    if UCRS_SKIP_RE.search(stem):
        return None
    if m := re.match(r"f(\d{3})(\d\d)(0[1-9]|1[0-2])(?!\d)", stem):
        return Entry(path, "UCRS Newsletter", Read(m[1], None, _full_year(m[2]), int(m[3])))
    if m := re.match(rf"0*(\d+)-({MONTH_ALT})(?:-(?:{MONTH_ALT}))?-(\d{{4}})", stem):
        return Entry(path, "UCRS Newsletter", Read(m[1], None, int(m[3]), read(f"{m[2]} {m[3]}").month))
    if m := re.match(rf"(?:ucrs-)?(?:rt-)?((?:\d+-)+)(\d{{4}}|\d\d)-({MONTH_ALT})(?![a-z])", stem):
        year = int(m[2]) if len(m[2]) == 4 else _full_year(m[2])
        nums, month = [int(n) for n in m[1].strip("-").split("-")], read(f"{m[3]} {year}").month
        if nums[0] < 10 and len(nums) == 2 and year >= 1976:
            return Entry(path, "Rail and Transit", Read(str(nums[1]), nums[0], year, month))
        return Entry(path, "UCRS Newsletter", Read(str(nums[0]), None, year, month))
    return None


def crawl_ucrs(site):
    for p, _ in files_on(site, site.get("upper-canada-railway-society-ucrs-and-its-publications")):
        if e := ucrs_entry(p):
            yield e


# ---------- linuxvoice.com ----------

def crawl_lv(site):
    """Number 1 is April 2014, then every month. The newest are linked directly, the others from a page each."""
    path = "creative-commons-issues/"
    page = site.get(path)
    pages = [page] + [site.get(p) for p in dict.fromkeys(site.path_of(h, path) or "" for h, _ in page.links())
                      if re.match(r"download-linux-voice-issue-\d+", p)]
    for page in pages:
        for p, _ in files_on(site, page):
            if m := re.fullmatch(r"Linux-Voice-Issue-0*(\d+)", _stem(p)):
                months = int(m[1]) + 2
                yield Entry(p, "Linux Voice", Read(m[1], None, 2014 + months // 12, months % 12 + 1))


# ---------- faa.gov: FAA Safety Briefing ----------

_JOINED_RE = re.compile(r"(january|march|may|july|september|november)(?=february|april|june|august|october|december)")


def crawl_faa(site):
    """A page per issue: 'faa-safety-briefing-septemberoctober-2021-0', 'mayjune-2024-faa-safety-briefing'."""
    path = "newsroom/safety-briefing/archived-faa-safety-briefing-magazine-issues"
    for p in dict.fromkeys(site.path_of(h, path) or "" for h, _ in site.get(path).links()):
        d = read(_JOINED_RE.sub(r"\1 ", p.rsplit("/", 1)[-1]).replace("-", " "))
        if "safety-briefing" not in p or not d.month:
            continue
        try:
            files = list(files_on(site, site.get(p)))
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
            continue
        whole = [f for f, _ in files if re.match(r"[A-Z][a-z]{2}[A-Z]?[a-z]*[-_ ]?20\d\d|.*(?:SB|Briefing)", _stem(f))
                 and "crossword" not in f.lower()]
        if whole:
            yield Entry(whole[0], "FAA Safety Briefing", Read(year=d.year, month=d.month))


# ---------- bnl.gov: Brookhaven Bulletin (weekly) ----------

def crawl_bnl(site):
    root = "bnlweb/pubaf/bulletin/"
    for year in dict.fromkeys(re.findall(r"year\.php\?q=(\d{4})", site.get(root).text)):
        for href, _ in site.get(root + "year.php", f"q={year}").links():
            p = site.path_of(href, root) or ""
            if m := re.search(r"/((?:19|20)\d\d)(0[1-9]|1[0-2])([0-3]\d)\w*\.pdf$", p):
                yield Entry(p, "Brookhaven Bulletin", Read(year=int(m[1]), month=int(m[2]), day=int(m[3])))


# ---------- iapsop.com: spiritualism, theosophy, psychical research, UFOs ----------

IAP_ROOT = "archive/materials/"
IAP_DUTCH_RE = re.compile(r"^(?:Licht en Waarheid|Mensch en Kosmos|Op De Grenzen|Ster in het Oosten|Theosofische Beweging|Tijdschrift voor"
                          r"|Anthroposophie \(Utrecht|Drieledige|Rozekruis|Theosophia \(Amsterdam|Toekomistig|Twee Werelden|Vrede$"
                          r"|Vrijmetselarij)", re.I)
# Magazines in other languages, by words that English names don't have; places in brackets are left out first.
IAP_FOREIGN_RE = re.compile(
    r"\b(?:la|le|les|el|los|las|il|lo|der|die|das|des|du|de|di|da|do|del|della|dello|e|y|et|und|fur|ein|pro|en|au|zum|sin"
    r"|revue|revista|rivista|zeitschrift|zentralblatt|archives|annales|cahiers|almanach|calendrier|entretiens|etudes|memoires|progres"
    r"|monde|mondo|tribune|union (?=spirit|espirit|magnet|occulte)|chaine|science astrale|influence astrale|diable|magie|humanite|curiosite|paix|gnose|gnosi|survie|blatter|christliche|theosophie|courriere|cemiterio|donde"
    r"|neue?|neues|neugeist|theosophisches?|theosophischer?|hermetisches|ubersinnliche|weisse|weltraumbote|lichtstrahlen|lotusbluten"
    r"|alba|alborea|biblioteca|buen|caridade|confraternal|consolador|constancia|cronaca|cruz|despertador|doutrina|estrella|estudios"
    r"|eternidade|evolucion|fe|fenice|feniks|filosofia|fraternidad|fraterniste|galileen|graphologie|guia|heraldo|humildade|iniciacion"
    r"|irradiacion|luce|lumieres?|luz|luzeiro|macrocosmo|magicien|mensageiro|mensaje|mensajera|naturisme|nouvel|nueva|obrero|opiniao"
    r"|pantacle|perdai|pitagoras|platonica|polyanthea|reflejo|reflexionen|reformador|reformirende|regenerador|religiao|renvador"
    r"|rincarnazione|seculo|semeador|senda|sendero|sentido|siglo|sombra|symbolisme|teosof\w+|teozof\w+|triangulo|tribuna|unificacao"
    r"|universo|vaincre|verdade?|veritable|vie|voie|voile|voz|wahrheit\w*|wort|wunder|iris|ley|croire|boazeo|avenir|etincelle"
    r"|affranchi|astrologue|astrosophie|eudia|regnabit|solograph|mouvement|initiation|force|forces|fleche|bieniste|initiatiques"
    r"|ezotericno|ihminen|iz|izida|kosmicke|okultizumu|okkul\w+|omatunto|pansophja|russkii|ruusu|sbornik|spiritisti\w*|teosoficheskoye"
    r"|tietaja|valoa?|vestnik|voprosy|yhteis|zhitno|mysteria|magikon|ilisos|krur|memra|mentalizm"
    r"|\w+(?:ique|iques|isme|ismo|ista|iste|istes|itas|iritas|irita|irite|iseur|ischen?|istische|uelle|uelles|acao|acion))\b"
    r"|\b[LD]'", re.I)


def iap_language(name: str) -> str | None:
    """None for a magazine that is neither English nor Dutch."""
    if IAP_DUTCH_RE.search(name):
        return "Dutch"
    return None if IAP_FOREIGN_RE.search(re.sub(r"\(.*?\)", " ", name)) else "English"


def iap_read(text: str) -> Read:
    """'Two Worlds V4 N210 Nov 20 1891', 'Magonia N16 Jul 1984'."""
    r = read(text)
    if r.issue is None and (m := re.search(r"(?<!\w)N(\d{1,4})(?!\d)", text)):
        r.issue = str(int(m[1]))
    if r.volume is None and (m := re.search(r"(?<!\w)V(\d{1,3})(?!\d)", text)):
        r.volume = int(m[1])
    return r


def crawl_iap(site):
    names = {}
    for href, name in site.get(IAP_ROOT).links():
        p = f"{(site.path_of(href, IAP_ROOT) or '').rstrip('/')}/"
        if re.fullmatch(rf"{IAP_ROOT}[^/]+/", p) and name:
            names.setdefault(p, name)
    for folder, name in names.items():
        language = iap_language(name)
        if not language:
            continue
        try:
            page = site.get(folder)
        except urllib.error.HTTPError as e:
            if e.code not in (403, 404):
                raise
            continue
        for p, text in files_on(site, page):
            if p.startswith(folder) and not re.search(r"\bindex\b|prospectus|supplement|contents", text, re.I):
                yield Entry(p, name, iap_read(text or _stem(p).replace("_", " ")), language)


# ---------- batc.org.uk: CQ-TV (amateur television) ----------

def crawl_batc(site):
    for p, text in files_on(site, site.get("cq-tv/cq-tv-archive/")):
        if m := re.match(r"cq-?tv-?(\d{1,3})(?!\d)", _stem(p), re.I):
            d = read(_stem(p).replace("-", " "))
            yield Entry(p, "CQ-TV", Read(m[1], None, d.year, d.month))


# ---------- ihpva.org: Human Power ----------

def crawl_hpv(site):
    """'08-v2n1-1982.pdf': the first number counts through; the first years only have a season, later ones only the number."""
    for p, _ in files_on(site, site.get("hparchive.htm")):
        if m := re.match(r"(?:hp)?(\d\d)-(.*)", _stem(p)):
            d = read(m[2].replace("-", " "))
            yield Entry(p, "Human Power", Read(str(int(m[1])), None, d.year, d.month))


# ---------- ecmwf.int: ECMWF Newsletter (weather forecasting) ----------

def crawl_ecmwf(site):
    path, seen = "en/publications/newsletters", set()
    for n in range(100):
        before = len(seen)
        for p, _ in files_on(site, site.get(path, f"page={n}")):
            m = re.search(r"newsletter-no-?(\d+)-([a-z]+)-(\d{4})", _stem(p))
            if m and p not in seen:
                seen.add(p)
                yield Entry(p, "ECMWF Newsletter", Read(m[1], None, int(m[3]), read(f"{m[2]} {m[3]}").month))
        if len(seen) == before:
            return


SITES = {s.NAME: s for s in (
    Site("worldradiohistory.com", "https://www.worldradiohistory.com", crawl_wrh, pause=5, genre="Electronics & radio"),
    Site("vintageapple.org", "https://vintageapple.org", crawl_va, genre="Computers"),
    Site("bitsavers.org", "https://bitsavers.org", crawl_bitsavers, genre="Computers"),
    Site("pixsoriginadventures.co.uk", "https://www.pixsoriginadventures.co.uk", crawl_pix, genre="Video games"),
    Site("msxcomputermagazine.nl", "https://msxcomputermagazine.nl", crawl_msx, genre="Computers"),
    Site("retromags.com", "https://www.retromags.com", crawl_retromags, pause=10, days=7, downloads=False, genre="Video games"),
    Site("usmodernist.org", "https://www.usmodernist.org", crawl_um, pause=2, genre="Architecture, art & design"),
    Site("luminist.org", "https://luminist.org", crawl_lum, pause=3, genre="Pulp & science fiction", files=LUM_FILES),
    Site("atarimania.com", "https://www.atarimania.com", crawl_am, pause=2, genre="Computers"),
    Site("fanac.org", "https://fanac.org", crawl_fanac, pause=3, genre="Pulp & science fiction"),
    Site("colorcomputerarchive.com", "https://colorcomputerarchive.com", crawl_cca, pause=3, genre="Computers"),
    Site("apple2.org.za", "https://mirrors.apple2.org.za", crawl_apple, pause=2, genre="Computers"),
    Site("whtech.com", "http://ftp.whtech.com", crawl_wht, pause=2, genre="Computers"),
    Site("vtda.org", "https://vtda.org", crawl_vtda, pause=60, days=90, genre="Computers"),
    Site("1000bit.it", "https://www.1000bit.it", crawl_bit, pause=3, genre="Computers"),
    Site("militairespectator.nl", "https://militairespectator.nl", crawl_ms, pause=2, genre="Military & weapons"),
    Site("onzeluchtmacht.nl", "https://onzeluchtmacht.nl", crawl_ol, pause=2, genre="Military & weapons"),
    Site("hparchive.com", "https://hparchive.com", crawl_hp, pause=2, genre="Electronics & radio"),
    Site("tpug.ca", "https://www.tpug.ca", crawl_tpug, pause=2, genre="Computers"),
    Site("muzines.co.uk", "https://www.muzines.co.uk", crawl_mz, pause=2, downloads=False, genre="Music & audio"),
    Site("sailplaneandgliding.co.uk", "https://sailplaneandgliding.co.uk", crawl_sg, pause=2, days=90,
         genre="Cars, trains, planes & boats", files="https:/"),
    Site("glidingaustralia.org", "https://magazine.glidingaustralia.org", crawl_ga, pause=2,
         genre="Cars, trains, planes & boats"),
    Site("telecomerfgoed.nl", "https://www.telecomerfgoed.nl", crawl_ptt, pause=2, genre="Electronics & radio",
         query_files=True),
    Site("eso.org", "https://messenger.eso.org", crawl_eso, pause=2, genre="Science", files="https://www.eso.org"),
    Site("slac.stanford.edu", "https://www.slac.stanford.edu", crawl_slac, pause=2, days=90, genre="Science"),
    Site("pyth.eu", "https://pyth.eu", crawl_pyth, pause=2, genre="Science"),
    Site("lvzc.be", "https://lvzc.be", crawl_lvzc, pause=2, genre="Cars, trains, planes & boats"),
    Site("pclosmag.com", "https://pclosmag.com", crawl_pclos, pause=2, genre="Computers", query_files=True),
    Site("cerncourier.com", "https://cerncourier.com", crawl_cern, pause=2, genre="Science"),
    Site("graflex.org", "https://journal.graflex.org", crawl_graflex, pause=2, genre="Photography"),
    Site("apple3.org", "https://apple3.org", crawl_a3, pause=2, days=90, genre="Computers"),
    Site("rcsoaringdigest.com", "https://www.rcsoaringdigest.com", crawl_rcsd, pause=2,
         genre="Cars, trains, planes & boats"),
    Site("ninfinger.org", "https://www.ninfinger.org", crawl_ninf, pause=2, days=90, genre="Science"),
    Site("vos.noaa.gov", "https://www.vos.noaa.gov", crawl_mwl, pause=2, days=90, genre="Science"),
    Site("nsta.org", "https://www.nsta.org", crawl_quantum, pause=2, days=90, genre="Science", files="https://static.nsta.org"),
    Site("cs.arizona.edu", "https://www2.cs.arizona.edu", crawl_weave, pause=2, days=90, genre="House, garden & crafts"),
    Site("marxists.org", "https://www.marxists.org", crawl_mia, pause=2, days=90, genre="Politics"),
    Site("pulpmags.org", "https://www.pulpmags.org", crawl_pulp, pause=2, days=90, genre="Pulp & science fiction"),
    Site("dutchbirding.nl", "https://dutchbirding.nl", crawl_db, pause=2, genre="Science"),
    Site("caltech.edu", "https://calteches.library.caltech.edu", crawl_caltech, pause=2, days=90, genre="Science"),
    Site("pigwa.net", "https://ftp.pigwa.net", crawl_pigwa, pause=2, genre="Computers"),
    Site("retro-commodore.eu", "https://retro-commodore.eu", crawl_rc, pause=2, downloads=False, genre="Computers"),
    Site("oud-utrecht.nl", "https://oud-utrecht.nl", crawl_ou, pause=2, genre="History"),
    Site("oudede.nl", "https://www.oudede.nl", crawl_ede, pause=2, genre="History"),
    Site("uschess.org", "http://uscf1-nyc1.aodhosting.com", crawl_uscf, pause=10, days=90, downloads=False,
         genre="Board games, role-playing & zines"),
    Site("britgo.org", "https://www.britgo.org", crawl_bgj, pause=2, days=90, genre="Board games, role-playing & zines"),
    Site("sac.ca", "https://sac.ca", crawl_sac, pause=2, genre="Cars, trains, planes & boats"),
    Site("bostonaudiosociety.org", "https://www.bostonaudiosociety.org", crawl_bas, pause=2, days=90, genre="Music & audio"),
    Site("pi4raz.nl", "https://www.pi4raz.nl", crawl_raz, pause=2, genre="Electronics & radio"),
    Site("nss.org", "https://nss.org", crawl_nss, pause=30, days=90, genre="Science"),
    Site("thekitesociety.org.uk", "https://thekitesociety.org.uk", crawl_kites, pause=2, days=90, genre="Hobby & outdoors"),
    Site("kitelife.com", "https://kitelife.com", crawl_kl, pause=2, days=90, genre="Hobby & outdoors"),
    Site("ayrs.org", "https://www.ayrs.org", crawl_ayrs, pause=2, days=90, genre="Cars, trains, planes & boats"),
    Site("soaringmuseum.org", "https://soaringmuseum.org", crawl_nsm, pause=2, days=90, genre="Cars, trains, planes & boats"),
    Site("railwaypages.com", "https://www.railwaypages.com", crawl_ucrs, pause=10, days=90,
         genre="Cars, trains, planes & boats"),
    Site("linuxvoice.com", "https://www.linuxvoice.com", crawl_lv, pause=2, days=90, genre="Computers"),
    Site("faa.gov", "https://www.faa.gov", crawl_faa, pause=2, genre="Cars, trains, planes & boats"),
    Site("bnl.gov", "https://www.bnl.gov", crawl_bnl, pause=2, days=90, genre="Science"),
    Site("iapsop.com", "https://iapsop.com", crawl_iap, pause=2, days=90, genre="Religion"),
    Site("batc.org.uk", "https://batc.org.uk", crawl_batc, pause=2, days=90, genre="Electronics & radio"),
    Site("ihpva.org", "https://ihpva.org", crawl_hpv, pause=2, days=90, genre="Cars, trains, planes & boats"),
    Site("ecmwf.int", "https://www.ecmwf.int", crawl_ecmwf, pause=2, genre="Science"),
)}
