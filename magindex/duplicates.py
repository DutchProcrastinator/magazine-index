"""Two or more scans of the same issue: find them, line up their pages and record which one to keep.

`compare()` matches the pages of two scans by picture (dHash), so /duplicates can show which pages one
scan has and the other lacks; page counts alone don't tell whether those are articles, ads or credits.
Nothing is deleted here: the choice goes to `dupe_choice` and scripts/apply_duplicates.py carries it out.

Usage: python -m magindex.duplicates    (reads the pages of all duplicates that weren't read yet)
"""
import functools
import io
import json
import os
import sys
import threading
import time

from . import db, pages

SAME = 16        # at most this many of 64 bits differ between two scans of one page
WIDTH = 160


def groups(con) -> list[list]:
    """Regular issues with the same series, number and volume, and no conflicting dates."""
    found = {}
    for r in con.execute(
            "SELECT item.*, series.name AS series_name, library.root AS root FROM item"
            " JOIN series ON series.id=item.series_id JOIN library ON library.id=item.library_id"
            " WHERE library.kind='magazines' AND item.missing=0 AND item.issue IS NOT NULL"
            " AND COALESCE(item.kind, 'regular')='regular' ORDER BY series.name COLLATE NOCASE,"
            " CAST(item.issue AS INTEGER), item.id"):
        for g in found.setdefault((r["series_id"], r["issue"], r["volume"]), []):
            if all(_same_date(r, o) for o in g):
                g.append(r)
                break
        else:
            found[r["series_id"], r["issue"], r["volume"]].append([r])
    return [g for gs in found.values() for g in gs if len(g) > 1]


def _same_date(a, b) -> bool:
    return all(a[f] is None or b[f] is None or a[f] == b[f] for f in ("year", "month"))


# ---------- pictures of the pages ----------

def _pdf_pages(path):
    import pypdfium2 as pdfium
    i, n = 0, 1
    while i < n:
        batch = []
        with pages._pdfium(False):   # a few pages at a time, and handed over without the lock, so the reader can go in between
            doc = pdfium.PdfDocument(path)
            try:
                n = len(doc)
                for i in range(i, min(i + 5, n)):
                    page = doc[i]
                    img = page.render(scale=WIDTH / (page.get_width() or WIDTH)).to_pil()
                    page.close()
                    batch.append((i, img))
                    if pages._urgent:   # the reader is waiting
                        break
            finally:
                doc.close()
        i += 1
        for k, img in batch:
            yield k, img.convert("L"), None


def _archive_pages(item, path):
    from PIL import Image
    names = json.loads(item["pages"])

    def small(i, data):
        img = Image.open(io.BytesIO(data))
        size = img.size
        img.draft("L", (WIDTH * 2, WIDTH * 3))
        return i, img.convert("L"), size

    if item["format"] == "zip":
        import zipfile
        with zipfile.ZipFile(path) as z:
            for i, name in enumerate(names):
                yield small(i, z.read(name))
    else:
        import libarchive
        index = {n: i for i, n in enumerate(names)}
        with libarchive.file_reader(path) as arc:
            for entry in arc:
                if entry.pathname in index:
                    yield small(index[entry.pathname], b"".join(entry.get_blocks()))


def read_pages(con, item) -> None:
    """Store the dHash of every page, and the size in pixels of the middle one (not for PDFs)."""
    path = os.path.join(item["root"], *item["relpath"].split("/"))
    item = pages.ensure_pages(con, item, path, urgent=False)
    hashes, sizes = {}, {}
    for i, img, size in (_pdf_pages(path) if item["format"] == "pdf" else _archive_pages(item, path)):
        hashes[i], sizes[i] = pages.dhash(img), size
    if not hashes:
        raise pages.PageError("no pages")
    order = sorted(hashes)
    mid = sizes[order[len(order) // 2]]
    con.execute("INSERT INTO page_hash (item_id, phash, hashes, width, height) VALUES (?,?,?,?,?)"
                " ON CONFLICT (item_id) DO UPDATE SET phash=excluded.phash, hashes=excluded.hashes,"
                " width=excluded.width, height=excluded.height",
                (item["id"], item["phash"], json.dumps([f"{hashes[i]:016x}" for i in order]), *(mid or (None, None))))
    con.commit()


def stored(con, item):
    """The page_hash row, unless the file changed since."""
    return con.execute("SELECT * FROM page_hash WHERE item_id=? AND phash=?", (item["id"], item["phash"])).fetchone()


# ---------- lining up two scans ----------

@functools.lru_cache(maxsize=256)
def align(a: tuple[int, ...], b: tuple[int, ...]) -> list[tuple[int, int]]:
    """Pairs (i, j) of matching pages, in order in both: the alignment with the most likeness."""
    def like(x, y):
        d = (x ^ y).bit_count()
        return SAME + 1 - d if d <= SAME else 0

    n, m = len(a), len(b)
    best = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            s = like(a[i], b[j])
            best[i][j] = max(best[i + 1][j], best[i][j + 1], s + best[i + 1][j + 1] if s else 0)
    out, i, j = [], 0, 0
    while i < n and j < m:
        s = like(a[i], b[j])
        if s and best[i][j] == s + best[i + 1][j + 1]:
            out.append((i, j))
            i, j = i + 1, j + 1
        elif best[i][j] == best[i + 1][j]:
            i += 1
        else:
            j += 1
    return out


def unmatched(pairs, n: int, m: int) -> tuple[list[int], list[int]]:
    """Pages (0-based) of a that b lacks, and the other way round. Between two matched pages the same number
    of unmatched pages on both sides is taken for the same pages scanned differently (dark, skewed, folded out)."""
    only_a, only_b, i, j = [], [], 0, 0
    for x, y in pairs + [(n, m)]:
        gap_a, gap_b = list(range(i, x)), list(range(j, y))
        if len(gap_a) != len(gap_b):
            only_a += gap_a
            only_b += gap_b
        i, j = x + 1, y + 1
    return only_a, only_b


def compare(con, group) -> dict:
    """Per item id: {'only': pages that no other scan in the group has, 'width', 'height'}; {} until all were read."""
    rows = {it["id"]: stored(con, it) for it in group}
    if not all(rows.values()):
        return {}
    hashes = {i: tuple(int(h, 16) for h in json.loads(r["hashes"])) for i, r in rows.items()}
    only = {i: set(range(len(h))) for i, h in hashes.items()}
    ids = list(hashes)
    for x, a in enumerate(ids):
        for b in ids[x + 1:]:
            pairs = align(hashes[a], hashes[b])
            ua, ub = unmatched(pairs, len(hashes[a]), len(hashes[b]))
            only[a] &= set(ua)
            only[b] &= set(ub)
    return {i: {"only": sorted(only[i]), "width": rows[i]["width"], "height": rows[i]["height"]} for i in ids}


# ---------- choices ----------

def choose(con, ids, keep) -> None:
    """Record for a group which items stay. Everything in `ids` that isn't in `keep` is to be removed."""
    if not keep or not set(keep) <= set(ids):
        raise ValueError("keep at least one of the group")
    con.executemany("INSERT OR REPLACE INTO dupe_choice (item_id, keep) VALUES (?,?)",
                    [(i, int(i in keep)) for i in ids])
    con.commit()


def undo(con, ids) -> None:
    con.executemany("DELETE FROM dupe_choice WHERE item_id=?", [(i,) for i in ids])
    con.commit()


def choices(con) -> dict:
    return {r["item_id"]: bool(r["keep"]) for r in con.execute("SELECT * FROM dupe_choice")}


def to_remove(con) -> list[dict]:
    """Scans the user chose to drop, with the one(s) kept; only while a kept copy is still there."""
    chosen, out = choices(con), []
    for g in groups(con):
        kept = [it for it in g if chosen.get(it["id"])]
        if kept:
            out += [{"id": it["id"], "root": it["root"], "relpath": it["relpath"], "size": it["size"],
                     "keep": [k["relpath"] for k in kept]} for it in g if chosen.get(it["id"]) is False]
    return out


# ---------- reading in the background ----------

_state = {"running": False, "todo": 0, "failed": {}}


def todo(con) -> list:
    return [it for g in groups(con) for it in g if not stored(con, it)]


def read_all(log=None) -> None:
    con = db.connect()
    try:
        items = todo(con)
        for n, it in enumerate(items):
            _state["todo"] = len(items) - n
            t = time.time()
            try:
                read_pages(con, it)
                _state["failed"].pop(it["id"], None)
                msg = "ok"
            except Exception as e:   # noqa: BLE001 - one unreadable file shouldn't stop the rest
                _state["failed"][it["id"]] = msg = str(e) or type(e).__name__
            if log:
                log(f"[{n + 1}/{len(items)}] {time.time() - t:.0f}s {it['relpath']}: {msg}")
    finally:
        _state.update(running=False, todo=0)
        con.close()


def start() -> None:
    if not _state["running"]:
        _state.update(running=True)
        threading.Thread(target=read_all, daemon=True, name="duplicates").start()


def state() -> dict:
    return dict(_state)


if __name__ == "__main__":
    db.init()
    read_all(log=lambda m: print(m, file=sys.stderr, flush=True))
