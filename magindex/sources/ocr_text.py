"""Take over the OCR text archive.org already has, for issues whose file there is identical to ours.

  python -m magindex.sources.ocr_text [--series ID ...] [--limit N] [--dry-run] [--again]

Same size, then same MD5: only then do the pages line up. As a last check two pages are read with
Tesseract and must resemble the same page of the imported text most. Issues that already have text are left alone.
Items that were looked up are remembered (table ocr_lookup) for RECHECK_DAYS, so a stopped run goes on where it was;
one that may hold an issue added since is looked up again. Runs every night, started by magazine-source-index.service when that is done.
The downloader calls take_one() for each issue it fetched from archive.org.
Works one at a time and pauses during the quiet hours of the downloader (Drive backup).
"""
import argparse
import collections
import gzip
import hashlib
import json
import os
import re
import subprocess
import time
import xml.etree.ElementTree as ET

from .. import db, download, ocr, pages
from . import _status, archive_org, base_name, switched_off

RECHECK_DAYS = 90
MAX_TEXT = 200 * 1024 * 1024   # unpacked; the largest issues have a few MB
TEXT, INDEX, XML = "_hocr_searchtext.txt.gz", "_hocr_pageindex.json.gz", "_djvu.xml"
WORD = re.compile(r"[a-zà-ÿ]{3,}")
# Their text puts hyphenated words on one line ("eer- der"). Not "voor- en nadelen".
SPLIT = re.compile(r"([a-zà-ÿ])[-¬] (?!(?:en|of|and|or|to|tot|und|oder)\b)([a-zà-ÿ])")


class Mismatch(Exception):
    """The text can't be used for this issue."""


def wanted(con, series=None) -> dict[int, dict]:
    """Magazine issues without text, by id."""
    rows = con.execute(
        "SELECT item.*, library.root AS root, series.name AS series, series.language AS language FROM item"
        " JOIN library ON library.id=item.library_id JOIN series ON series.id=item.series_id"
        " WHERE item.missing=0 AND library.kind='magazines' AND COALESCE(item.format, '')<>'epub'"
        " AND NOT EXISTS (SELECT 1 FROM page_text WHERE item_id=item.id)"
        " AND NOT EXISTS (SELECT 1 FROM item_ocr WHERE item_id=item.id AND status IN ('running', 'done'))")
    return {r["id"]: dict(r) for r in rows if not series or r["series_id"] in series}


def candidates(con, items) -> dict[str, str]:
    """Items at archive.org that may hold one of these files, those that hold the most first,
    each with the time the newest of those issues was added here."""
    by_series = collections.defaultdict(list)
    for i in items.values():
        by_series[i["series_id"]].append(i)
    hits, newest = collections.Counter(), {}
    for sid, own in by_series.items():
        region, sizes = base_name(own[0]["series"])[1], {i["size"] for i in own}
        for o in con.execute("SELECT * FROM source_item WHERE series_id=? AND source=?", (sid, archive_org.NAME)):
            if o["file"]:   # the size is that of the file itself
                match = [i for i in own if i["size"] == o["size"]] if o["size"] in sizes else []
            else:
                match = [i for i in own if (not o["size"] or o["size"] >= i["size"])
                         and _status(o, [i], region, False, undated="have") == "have"]
            if match:
                hits[o["ident"]] += 1
                newest[o["ident"]] = max(newest.get(o["ident"], ""), *(i["added_at"] for i in match))
    return {ident: newest[ident] for ident, _ in hits.most_common()}


def original_of(name: str, files: dict) -> str | None:
    """The uploaded file a derived file was made from."""
    for _ in range(10):
        f = files.get(name)
        if not f:
            return None
        if f.get("source") == "original":
            return name
        name = f.get("original")
        name = name[0] if isinstance(name, list) and name else name
    return None


def text_files(name: str, files: dict) -> dict[str, str]:
    """{suffix: file name} of the OCR results made from the uploaded file `name`."""
    return {s: n for n in files for s in (TEXT, INDEX, XML)
            if n.endswith(s) and str(files[n].get("private")) != "true" and original_of(n, files) == name}


def _md5(path) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        while block := f.read(4 * 1024 * 1024):
            h.update(block)
    return h.hexdigest()


def _read(ident: str, file: str) -> bytes:
    with archive_org.open_file(ident, file) as r:
        if file.endswith(".gz"):
            r = gzip.GzipFile(fileobj=r)
        data = r.read(MAX_TEXT + 1)
    if len(data) > MAX_TEXT:
        raise Mismatch(f"{file} is too large")
    return data


def split_pages(text: bytes, index: bytes) -> list[str]:
    text = text.decode("utf-8", "replace")
    return [text[p[0]:p[1]] for p in json.loads(index)]


def xml_pages(data: bytes) -> list[str]:
    """Older items: one OBJECT per page, holding PARAGRAPH > LINE > WORD."""
    return ["\n\n".join("\n".join(" ".join((w.text or "").strip() for w in line.iter("WORD"))
                                  for line in par.iter("LINE")) for par in page.iter("PARAGRAPH"))
            for page in ET.fromstring(data).iter("OBJECT")]


def fetch(ident: str, found: dict[str, str]) -> list[str]:
    if TEXT in found and INDEX in found:
        raw = split_pages(_read(ident, found[TEXT]), _read(ident, found[INDEX]))
    elif XML in found:
        raw = xml_pages(_read(ident, found[XML]))
    else:
        raise Mismatch("no text there")
    return [SPLIT.sub(r"\1\2", ocr.clean(t)) for t in raw]


def _words(text: str) -> collections.Counter:
    return collections.Counter(WORD.findall(text.lower()))


def _alike(a, b) -> float:
    return sum((a & b).values()) / max(sum(a.values()), sum(b.values()), 1)


def check(item, path, lang, texts) -> None:
    """The wordiest page of each half, read here, must resemble that same page most."""
    words = [_words(t) for t in texts]
    half = len(words) // 2
    for part in (range(half), range(half, len(words))):
        n = max(part, key=lambda i: sum(words[i].values()), default=None)
        if n is None or sum(words[n].values()) < 80:
            raise Mismatch("too little text to check the pages")
        own = _words(ocr.ocr_page(item, path, n, lang))
        score = [_alike(own, w) for w in words]
        if score[n] < 0.3 or score[n] < max(score):
            raise Mismatch(f"page {n + 1} has other text here")


def store(con, item, lang, texts, origin) -> bool:
    """All pages in one go; False when the issue got text in the meantime."""
    con.execute("BEGIN IMMEDIATE")
    try:
        if con.execute("SELECT 1 FROM page_text WHERE item_id=?1 UNION ALL"
                       " SELECT 1 FROM item_ocr WHERE item_id=?1 AND status='running'", (item["id"],)).fetchone():
            con.rollback()
            return False
        con.executemany("INSERT INTO page_text (item_id, page, text) VALUES (?,?,?)",
                        [(item["id"], n, t) for n, t in enumerate(texts)])
        con.execute("INSERT INTO item_ocr (item_id, status, lang, pages_done, page_count, chars, source, started_at,"
                    " finished_at) VALUES (?,'done',?,?,?,?,?,datetime('now'),datetime('now'))"
                    " ON CONFLICT(item_id) DO UPDATE SET status='done', lang=excluded.lang, error=NULL, seconds=NULL,"
                    " pages_done=excluded.pages_done, page_count=excluded.page_count, chars=excluded.chars,"
                    " source=excluded.source, started_at=excluded.started_at, finished_at=excluded.finished_at",
                    (item["id"], lang, len(texts), len(texts), sum(map(len, texts)), origin))
        con.commit()
        return True
    except BaseException:
        con.rollback()
        raise


def take(con, item, ident, name, files, md5s) -> int:
    """Import one issue; returns the number of pages."""
    found = text_files(name, files)
    if not (XML in found or TEXT in found and INDEX in found):
        raise Mismatch("no text there")
    path = os.path.join(item["root"], *item["relpath"].split("/"))
    if item["id"] not in md5s:
        md5s[item["id"]] = _md5(path)
    if md5s[item["id"]] != files[name].get("md5"):
        raise Mismatch("same size, other content")
    item = pages.ensure_pages(con, item, path, urgent=False)
    texts = fetch(ident, found)
    if len(texts) != item["page_count"]:
        raise Mismatch(f"{len(texts)} pages there, {item['page_count']} here")
    lang = ocr.lang_for(con, item)
    check(item, path, lang, texts)
    if not store(con, item, lang, texts, f"{archive_org.NAME}/{ident}/{name}"):
        raise Mismatch("has text by now")
    return len(texts)


def _files(ident: str) -> dict[str, dict]:
    listed = archive_org._get(f"https://archive.org/metadata/{archive_org.urllib.parse.quote(ident)}/files")
    return {f["name"]: f for f in listed.get("result", []) if f.get("name")}


def take_one(con, item_id: int, ident: str, remote: dict) -> int:
    """Import the text for an issue just downloaded as file `remote` (name, md5) of `ident`."""
    item = wanted(con).get(item_id)
    if not item:
        raise Mismatch("has text by now")
    # The downloader has checked the MD5 already.
    return take(con, item, ident, remote["name"], _files(ident), {item_id: remote["md5"]} if remote["md5"] else {})


def _wait_quiet(log):
    while end := download.quiet_until():
        log(f"paused until {end}")
        time.sleep(300)


def run(con, series=None, limit=None, dry=False, again=False, log=print) -> collections.Counter:
    items, md5s, count = wanted(con, series), {}, collections.Counter()
    seen = {} if again else {r[0]: r[1] for r in con.execute(
        "SELECT ident, checked_at FROM ocr_lookup WHERE checked_at > datetime('now', ?)", (f"-{RECHECK_DAYS} days",))}
    todo = [i for i, added in candidates(con, items).items() if i not in seen or added > seen[i]]
    log(f"{len(items)} issues without text, {len(todo)} items to look up")
    for n, ident in enumerate(todo, 1):
        _wait_quiet(log)
        by_size = collections.defaultdict(list)
        for i in items.values():
            by_size[i["size"]].append(i)
        if not by_size:
            break
        try:
            files = _files(ident)
        except Exception as e:   # noqa: BLE001 - looked up again next time
            count["lookup failed"] += 1
            log(f"[{n}/{len(todo)}] {ident}: {e}")
            continue
        complete = True
        for name, f in files.items():
            if f.get("source") != "original" or not archive_org.ISSUE_FILE_RE.search(name):
                continue
            for item in by_size.get(int(f.get("size") or 0), []):
                if item["id"] not in items:
                    continue
                if limit and count["imported"] + count["same size"] >= limit:
                    return count
                label = f"[{n}/{len(todo)}] {item['relpath']}"
                if dry:
                    count["same size"] += 1
                    log(f"{label}: same size as {ident}/{name}")
                    del items[item["id"]]
                    continue
                _wait_quiet(log)
                t = time.time()
                try:
                    k = take(con, item, ident, name, files, md5s)
                except (Mismatch, subprocess.TimeoutExpired) as e:   # Tesseract hangs on some pages, every time
                    count["not usable"] += 1
                    log(f"{label}: {e} ({ident}/{name})")
                except Exception as e:   # noqa: BLE001 - one bad issue doesn't end the run
                    count["failed"] += 1
                    complete = False
                    log(f"{label}: failed: {e} ({ident}/{name})")
                else:
                    count["imported"] += 1
                    del items[item["id"]]
                    log(f"{label}: {k} pages from {ident}/{name} ({time.time() - t:.0f}s)")
        # Only when all of the library was looked at: another series may have files in the same item.
        if complete and not dry and not series:
            con.execute("INSERT INTO ocr_lookup (ident) VALUES (?) ON CONFLICT(ident)"
                        " DO UPDATE SET checked_at=datetime('now')", (ident,))
            con.commit()
    return count


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--series", type=int, nargs="*", help="only these series ids")
    ap.add_argument("--limit", type=int, help="stop after this many issues")
    ap.add_argument("--dry-run", action="store_true", help="only list files of the same size")
    ap.add_argument("--again", action="store_true", help="also items that were looked up before")
    a = ap.parse_args()
    db.init()
    con = db.connect()
    if archive_org.NAME in switched_off(con):
        print("archive.org is switched off in the settings", flush=True)   # not a failure: this runs every night
        return
    count = run(con, a.series, a.limit, a.dry_run, a.again, log=lambda m: print(m, flush=True))
    print(", ".join(f"{n} {k}" for k, n in count.items()) or "nothing found")


if __name__ == "__main__":
    main()
