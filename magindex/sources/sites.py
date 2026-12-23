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
)}
