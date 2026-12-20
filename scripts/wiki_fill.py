#!/usr/bin/env python3
"""Fill empty series details from Wikipedia for series with >= MIN issues (dry run unless --apply).

Run on LXC 305 from /opt/magazine-index as magindex:
  MAGINDEX_DATA=/var/lib/magazine-index .venv/bin/python -I scripts/wiki_fill.py [--min 15] [--apply] [--map FILE]
--map: TSV "series name<TAB>wikipedia title" overrides ('-' = skip). Without a map entry the top search hit
for "<name> magazine" is used only if its title (without a parenthesised suffix) equals the name.
Only empty fields are filled.
"""
import sys
import time
import urllib.error
sys.path.insert(0, "/opt/magazine-index")
from magindex import db, wiki  # noqa: E402


def retry(fn, *a):
    for k in range(5):
        try:
            return fn(*a)
        except urllib.error.HTTPError as e:
            if e.code != 429:
                raise
            time.sleep(20 * (k + 1))
    return fn(*a)


def main(argv):
    apply = "--apply" in argv
    mn = int(argv[argv.index("--min") + 1]) if "--min" in argv else 15
    over = {}
    if "--map" in argv:
        for line in open(argv[argv.index("--map") + 1], encoding="utf-8"):
            if "\t" in line:
                a, b = line.rstrip("\n").split("\t", 1)
                over[a] = b
    con = db.connect()
    rows = con.execute("SELECT s.*, COUNT(i.id) AS n FROM series s JOIN item i ON i.series_id=s.id AND i.missing=0"
                       " JOIN library l ON l.id=s.library_id WHERE l.kind='magazines' GROUP BY s.id HAVING n>=?"
                       " ORDER BY n DESC", (mn,)).fetchall()
    for s in rows:
        if s["description"]:
            continue
        lang = "nl" if (s["language"] or "").lower() == "dutch" else "en"
        title = over.get(s["name"])
        if title == "-":
            print(f"skip\t{s['name']}")
            continue
        if not title:
            hits = retry(wiki.search, s["name"] + " magazine", lang)
            time.sleep(2)
            t = hits[0]["title"] if hits else ""
            name = s["name"].lower()
            # the hit's base title must equal the name ("Arcade (comics magazine)" matched UK Arcade)
            base = t.lower().split(" (")[0]
            title = t if t and (base == name or (base.startswith(name) and len(name) > 6)) else None
        if not title:
            print(f"nohit\t{s['name']}")
            continue
        try:
            data = retry(wiki.fetch, title, lang)
        except (KeyError, ValueError, urllib.error.URLError) as e:
            print(f"error\t{s['name']}\t{title}\t{e!r}")
            continue
        finally:
            time.sleep(3)
        sets = {f: v for f, v in data.items() if v and not s[f]}
        print(f"{'set' if apply else 'would'}\t{s['name']}\t{title}\t{sorted(sets)}\t{(data.get('description') or '')[:90]!r}")
        if apply and sets:
            con.execute(f"UPDATE series SET {', '.join(f + '=?' for f in sets)} WHERE id=?", [*sets.values(), s["id"]])
            con.commit()


if __name__ == "__main__":
    main(sys.argv[1:])
