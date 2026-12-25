"""Looks for issues in the library that are in a language the user doesn't want, and moves them to the trash.

Runs after the hourly scan: python -m magindex.language_check [--dry-run] [--all] [ITEM_ID ...]
An issue is judged by its text: the OCR text, or for a new issue without any a few pages read with Tesseract. Issues
that were already there before the first run only count once they have OCR text, because sampling the whole library
takes hours of disk time (`--all` does it anyway). Not enough text, or a mixture with a wanted language: it stays.
An issue is moved to the trash (magindex/trash.py) once: after restoring, it is left alone. Issues in the folder of
their own language ("! German") also stay when that language is switched off again.
"""
import argparse
import json
import os
import sys

from . import db, epub, languages, ocr, pages, trash

SAMPLE = (0.3, 0.42, 0.54, 0.66, 0.78)   # places in the issue, away from covers and most ads
MARKS = "item_language.phash IS NOT item.phash"


def _stored_text(con, item) -> str:
    return "\n".join(r[0] or "" for r in con.execute("SELECT text FROM page_text WHERE item_id=? ORDER BY page",
                                                     (item["id"],)))


def _sample_text(con, item) -> str:
    path = os.path.join(item["root"], *item["relpath"].split("/"))
    item = pages.ensure_pages(con, item, path, urgent=False)
    n, texts = item["page_count"] or 0, []
    if item["format"] == "epub":
        with epub.Book(path) as book:
            return "\n".join(book.text(p) for p in json.loads(item["pages"]))
    for page in dict.fromkeys(int(n * s) for s in SAMPLE if n):
        texts.append(ocr.ocr_page(item, path, page, "eng"))   # good enough to recognise words of other languages
    return "\n".join(texts)


def todo(con, since: str | None, ids=()) -> list:
    """Issues to look at: [row with `has_text`]. `since`: without text only the ones added from then on."""
    where, args = "", []
    if ids:
        where, args = f" AND item.id IN ({','.join('?' * len(ids))})", list(ids)
    return [r for r in con.execute(f"""
        SELECT item.*, library.root AS root, COALESCE(item_ocr.status, '')='done' AS has_text,
               item_language.item_id AS looked, item_language.source AS looked_at, {MARKS} AS changed
        FROM item JOIN library ON library.id=item.library_id LEFT JOIN item_ocr ON item_ocr.item_id=item.id
        LEFT JOIN item_language ON item_language.item_id=item.id
        WHERE library.kind='magazines' AND item.missing=0{where} ORDER BY item.id""", args).fetchall()
            if (not r["looked"] or r["changed"] or r["looked_at"] == "unclear" and r["has_text"])
            and (r["has_text"] or since is None or r["added_at"] >= since)]


def look(con, item, wanted) -> str | None:
    """Find out and remember an issue's language, if that is an unwanted one."""
    clear, lang = languages.foreign(_stored_text(con, item), wanted) if item["has_text"] else (False, None)
    source = "text"
    if not clear and not item["has_text"]:
        clear, lang = languages.foreign(_sample_text(con, item), wanted)
        source = "sample" if clear else "unclear"
    con.execute("INSERT INTO item_language (item_id, phash, language, source) VALUES (?,?,?,?) ON CONFLICT (item_id)"
                " DO UPDATE SET phash=excluded.phash, language=excluded.language, source=excluded.source,"
                " trashed=0, checked_at=datetime('now')", (item["id"], item["phash"], lang, source))
    con.commit()
    return lang


def unwanted(con) -> list:
    """Issues found in a language that isn't wanted (now), which haven't been in the trash for it yet."""
    wanted = languages.enabled(con)
    return [r for r in con.execute(f"""
        SELECT item.id, item.relpath, item_language.language FROM item_language
        JOIN item ON item.id=item_language.item_id JOIN series ON series.id=item.series_id
        WHERE item.missing=0 AND item_language.trashed=0 AND item_language.language IS NOT NULL AND NOT ({MARKS})
        AND item_language.language IS NOT series.language ORDER BY item.id""") if r["language"] not in wanted]


def remove(con) -> int:
    """Move them to the trash, if the user wants that."""
    if not languages.auto_delete(con):
        return 0
    n = 0
    for r in unwanted(con):
        n += trash.enqueue(con, [r["id"]], f"in {r['language']}")
        con.execute("UPDATE item_language SET trashed=1 WHERE item_id=?", (r["id"],))
        con.commit()
        print(f"to the trash, in {r['language']}: {r['relpath']}", flush=True)
    return n


def run(con, everything=False, dry_run=False, ids=()) -> int:
    since = db.get_setting(con, "language_since")
    if since is None:   # the issues that are here now are only judged by their OCR text
        since = con.execute("SELECT datetime('now')").fetchone()[0]
        if not dry_run:
            db.set_setting(con, "language_since", since)
    wanted, failed = languages.enabled(con), 0
    rows = todo(con, None if everything or ids else since, ids)
    for r in rows:
        try:
            if dry_run:
                text = _stored_text(con, r) if r["has_text"] else _sample_text(con, r)
                clear, lang = languages.foreign(text, wanted)
                if lang or not clear:
                    print(f"{lang or 'unclear'}: {r['id']} {r['relpath']}", flush=True)
            else:
                look(con, r, wanted)
        except Exception as e:  # noqa: BLE001 - an unreadable issue is tried again at the next run
            con.rollback()
            failed += 1
            print(f"can't read {r['relpath']}: {e!r}", file=sys.stderr, flush=True)
    print(f"{len(rows)} issues looked at{f', {failed} not readable' if failed else ''}", flush=True)
    return 0 if dry_run else remove(con)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("ids", nargs="*", type=int, metavar="ITEM_ID")
    ap.add_argument("--all", action="store_true", help="also sample older issues without OCR text (hours)")
    ap.add_argument("--dry-run", action="store_true", help="only print what is found")
    a = ap.parse_args()
    db.init()
    run(db.connect(), a.all, a.dry_run, a.ids)


if __name__ == "__main__":
    main()
