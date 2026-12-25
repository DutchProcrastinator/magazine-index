"""On-demand OCR: Tesseract per page into page_text (+ FTS5 index page_fts).

Run for chosen items only (DECISIONS 2026-12-19):
  python -m magindex.ocr ITEM_ID [ITEM_ID ...] [--force]
or from the app, which queues jobs (magindex/jobs.py) that run one at a time.
Pages come from pages.get_page (PDFs rendered at 1800 px, low pdfium priority so the reader
goes first). Tesseract runs single-threaded per page, WORKERS pages at a time.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from functools import cache
from pathlib import Path

from . import db, epub, languages, pages

WORKERS = int(os.environ.get("MAGINDEX_OCR_WORKERS", "3"))
# series.language (lowercased) -> tesseract; default eng
LANGS = {"nl": "nld+eng", **{n.lower(): f"{k[1]}+eng" for n, k in languages.KNOWN.items() if n != "English"}}

_running: dict[int, dict] = {}  # item_id -> live progress


@cache
def _installed() -> set | None:
    """Tesseract's language models, None if it can't say."""
    try:
        out = subprocess.run(["tesseract", "--list-langs"], capture_output=True, text=True, timeout=30).stdout
    except OSError:
        return None
    return set(out.split()) or None


def lang_for(con, item) -> str:
    row = con.execute("SELECT language FROM series WHERE id=?", (item["series_id"],)).fetchone()
    lang = LANGS.get((row["language"] or "").lower() if row else "", "eng")
    have = _installed()
    return lang if not have or set(lang.split("+")) <= have else "eng"


def _page_image(item, path, n) -> tuple[Path, bool]:
    """(image path, is_temp) for page n."""
    if item["format"] == "pdf":
        return pages._render_pdf(item, path, n, urgent=False), False
    data, mime = pages.get_page(item, path, n)
    if isinstance(data, Path):
        return data, False
    f = tempfile.NamedTemporaryFile(suffix="." + mime.split("/")[-1], delete=False)
    f.write(data)
    f.close()
    return Path(f.name), True


def ocr_page(item, path, n, lang) -> str:
    if item["format"] == "epub":   # has its text already
        with epub.Book(path) as book:
            return book.text(json.loads(item["pages"])[n])
    img, temp = _page_image(item, path, n)
    try:
        p = subprocess.run(["tesseract", str(img), "stdout", "-l", lang, "--psm", "3"],
                           capture_output=True, text=True, timeout=300,
                           env={**os.environ, "OMP_THREAD_LIMIT": "1"})
        if p.returncode != 0:
            raise pages.PageError(f"tesseract failed on page {n + 1}: {p.stderr.strip()[-200:]}")
        return clean(p.stdout)
    finally:
        if temp:
            img.unlink(missing_ok=True)


def clean(text: str) -> str:
    """Drop lines without a single real word (scan noise, ruled lines), collapse blank runs and
    rejoin words hyphenated across lines ("be-\nkijken" -> "bekijken\n") so search finds them."""
    out, blank = [], False
    for line in text.splitlines():
        line = line.rstrip()
        if not any(len(w) >= 2 and sum(c.isalpha() for c in w) >= 2 for w in line.split()):
            if out and not blank:
                out.append("")
            blank = True
            continue
        out.append(line)
        blank = False
    return HYPHEN.sub(r"\1\2\n", "\n".join(out).strip())


# lowercase letter, hyphen at line end, lowercase continuation: move the rest of the word up
HYPHEN = re.compile(r"([a-zà-ÿ])[-¬]\n([a-zà-ÿ][^\s]*) ?")


def status(con, item_id) -> dict | None:
    live = _running.get(item_id)
    if live:
        return dict(live)
    row = con.execute("SELECT * FROM item_ocr WHERE item_id=?", (item_id,)).fetchone()
    return dict(row) if row else None


def run(item_id, force=False, log=None) -> dict:
    con = db.connect()
    item = con.execute("SELECT item.*, library.root AS root FROM item JOIN library ON library.id=item.library_id"
                       " WHERE item.id=?", (item_id,)).fetchone()
    if not item:
        raise ValueError(f"no item {item_id}")
    path = os.path.join(item["root"], *item["relpath"].split("/"))
    lang = lang_for(con, item)
    live = _running.setdefault(item_id, {"item_id": item_id})
    live.update(status="running", lang=lang, pages_done=0)
    con.execute("INSERT INTO item_ocr (item_id, status, lang, started_at) VALUES (?, 'running', ?, datetime('now'))"
                " ON CONFLICT(item_id) DO UPDATE SET status='running', lang=excluded.lang, error=NULL,"
                " started_at=excluded.started_at, finished_at=NULL", (item_id, lang))
    con.commit()
    try:
        item = pages.ensure_pages(con, item, path, urgent=False)
        n = item["page_count"] or 0
        live["page_count"] = n
        done = set() if force else {r[0] for r in con.execute(
            "SELECT page FROM page_text WHERE item_id=?", (item_id,))}
        if force:
            con.execute("DELETE FROM page_text WHERE item_id=?", (item_id,))
            con.execute("UPDATE item_ocr SET source=NULL WHERE item_id=?", (item_id,))
            con.commit()
        todo = [i for i in range(n) if i not in done]
        live["pages_done"] = n - len(todo)
        t0 = time.time()

        def one(i):
            return i, ocr_page(item, path, i, lang)

        with ThreadPoolExecutor(WORKERS) as pool:
            for i, text in pool.map(one, todo):
                # no INSERT OR REPLACE: REPLACE skips the delete trigger, leaving stale FTS rows
                con.execute("DELETE FROM page_text WHERE item_id=? AND page=?", (item_id, i))
                con.execute("INSERT INTO page_text (item_id, page, text) VALUES (?,?,?)", (item_id, i, text))
                con.execute("UPDATE item_ocr SET pages_done=?, page_count=? WHERE item_id=?",
                            (live["pages_done"] + 1, n, item_id))
                con.commit()
                live["pages_done"] += 1
                if log:
                    el = time.time() - t0
                    k = live["pages_done"] - (n - len(todo))
                    log(f"page {i + 1}/{n}: {len(text)} chars, {el / k:.1f} s/page")
        chars = con.execute("SELECT SUM(LENGTH(text)) FROM page_text WHERE item_id=?", (item_id,)).fetchone()[0] or 0
        con.execute("UPDATE item_ocr SET status='done', pages_done=?, page_count=?, chars=?, seconds=?,"
                    " finished_at=datetime('now') WHERE item_id=?", (n, n, chars, round(time.time() - t0), item_id))
        con.commit()
        return {"pages": n, "chars": chars, "seconds": round(time.time() - t0)}
    except Exception as e:
        con.execute("UPDATE item_ocr SET status='error', error=?, finished_at=datetime('now') WHERE item_id=?",
                    (str(e)[:500], item_id))
        con.commit()
        raise
    finally:
        con.close()


def full_text(con, item_id) -> str:
    """All pages with 1-based page markers, as sent to the summariser."""
    return "\n\n".join(f"=== Page {r['page'] + 1} ===\n{r['text']}" for r in con.execute(
        "SELECT page, text FROM page_text WHERE item_id=? ORDER BY page", (item_id,)))


SEARCH_SQL = ("SELECT p.item_id, p.page, snippet(page_fts, 0, '[', ']', ' … ', 12) AS snip"
              " FROM page_fts JOIN page_text p ON p.id = page_fts.rowid"
              " JOIN item ON item.id = p.item_id WHERE page_fts MATCH ? AND item.missing=0"
              " ORDER BY rank LIMIT ?")


def search(con, q, limit=200):
    """FTS5 search: FTS syntax if it parses (phrases, OR, prefix*), else every word quoted and ANDed."""
    import sqlite3
    try:
        return con.execute(SEARCH_SQL, (q, limit)).fetchall()
    except sqlite3.OperationalError:
        words = " ".join(f'"{w}"' for w in q.replace('"', " ").split())
        return con.execute(SEARCH_SQL, (words, limit)).fetchall() if words else []


def main(argv):
    force = "--force" in argv
    ids = [int(a) for a in argv if a.isdigit()]
    if not ids:
        sys.exit(__doc__)
    db.init()
    for i in ids:
        print(f"item {i}: {run(i, force, log=lambda m: print(m, flush=True))}", flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
