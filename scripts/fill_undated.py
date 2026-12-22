"""One-off (2026-12-22): dates for single issues without one in the filename, read from their pages.

Stored as manual edits (meta.set_fields); only fills fields that are still empty, apart from
CLEAR (a wrong issue number). Run on the app host as magindex:
  MAGINDEX_DATA=/var/lib/magazine-index .venv/bin/python -I scripts/fill_undated.py [--apply]
"""
import sys

sys.path.insert(0, "/opt/magazine-index")
from magindex import db, meta  # noqa: E402

# (series, title) -> values
FILL = {
    ("Capcom Nation", "Capcom Nation Issue 1 Sample"): {"year": 1997},              # copyright line
    ("EDGE", "EDGE Issue 324"): {"year": 2018, "month": 11},                        # printed on the cover
    ("GameFan", "GameFan Books Mortal Kombat 3 Komplete"): {"year": 1995},          # copyright line
    ("GameFan", "GameFan's Ultimate Codebook Issue 1"): {"year": 2000},             # "1999, 2000"
    ("The Team Sega Newsletter", "The Team Sega Newsletter Issue 6 (April)"): {"year": 1989},   # cover: April '89
    ("VideoGames The Ultimate Gaming Magazine", "Video Games The Ultimate Gaming Magazine Mortal Kombat"):
        {"year": 1995, "kind": "special"},                                          # copyright line
    # Total 64: monthly, counted from #3 (April 1997). The US copies came out later, so no month for them.
    ("Total 64", "Total 64 Issue 5"): {"year": 1997, "month": 6},
    ("Total 64", "Total 64 Issue 08 (USA)"): {"year": 1997},
    ("Total 64", "Total 64 Issue 09 (USA)"): {"year": 1997},
    ("Total 64", "Total 64 Issue 11"): {"year": 1997, "month": 12},
    ("Total 64", "Total 64 Issue 18"): {"year": 1998, "month": 7},
}
# "9" is a misread: the special has no number.
CLEAR = {("VideoGames The Ultimate Gaming Magazine", "Video Games The Ultimate Gaming Magazine Mortal Kombat"): "issue"}
GENRES = {"Grey Matters": "Atari, Handheld, Company newsletter, Tips & cheats"}   # Atari Lynx magazine

apply = "--apply" in sys.argv
con = db.connect()
for (series, title), values in FILL.items():
    rows = con.execute("SELECT item.* FROM item JOIN series ON series.id=item.series_id"
                       " WHERE series.name=? AND item.title=? AND item.missing=0", (series, title)).fetchall()
    if len(rows) != 1:
        print("SKIPPED", title, len(rows), "items")
        continue
    r = rows[0]
    new = {f: v for f, v in values.items() if r[f] is None}
    if CLEAR.get((series, title)) and r[CLEAR[series, title]] is not None:
        new[CLEAR[series, title]] = None
    print(title, "->", new)
    if apply and new:
        meta.set_fields(con, r["id"], new)
for name, genres in GENRES.items():
    n = con.execute("SELECT count(*) FROM series WHERE name=? AND coalesce(genres,'')=''", (name,)).fetchone()[0]
    print(name, "->", genres if n else "has genres")
    if apply and n:
        con.execute("UPDATE series SET genres=? WHERE name=? AND coalesce(genres,'')=''", (genres, name))
if apply:
    con.commit()
