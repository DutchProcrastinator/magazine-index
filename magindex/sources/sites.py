"""The sites read by catalog.py: how to get a list of issues out of each."""
import re
import urllib.error

from .catalog import FILE_RE, Entry, Site, pretty, read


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


SITES = {s.NAME: s for s in (
    Site("worldradiohistory.com", "https://www.worldradiohistory.com", crawl_wrh, pause=5, genre="Electronics & radio"),
    Site("vintageapple.org", "https://vintageapple.org", crawl_va, genre="Computers"),
    Site("bitsavers.org", "https://bitsavers.org", crawl_bitsavers, genre="Computers"),
    Site("pixsoriginadventures.co.uk", "https://www.pixsoriginadventures.co.uk", crawl_pix, genre="Video games"),
    Site("msxcomputermagazine.nl", "https://msxcomputermagazine.nl", crawl_msx, genre="Computers"),
    Site("retromags.com", "https://www.retromags.com", crawl_retromags, pause=10, days=7, downloads=False, genre="Video games"),
)}
