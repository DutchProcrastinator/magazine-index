"""Power Unlimited: year and month from the jaargang folders.

Jaargang N = year 1992 + N (1 = 1993). Months follow the issue's position in the
jaargang: 12 issues = Jan..Dec, 11 = Jan..Jul + Sep..Dec (summer double issue);
other counts keep a cover-read month from the same year, else a year only. Items with a manual year edit are skipped.

Run on the app host as magindex:
  MAGINDEX_DATA=/var/lib/magazine-index .venv/bin/python -I scripts/derive_pu_dates.py [--apply]
"""
import collections
import sys

sys.path.insert(0, "/opt/magazine-index")
from magindex import db, meta  # noqa: E402
from magindex.parse import parse_path  # noqa: E402

apply = "--apply" in sys.argv
con = db.connect()
rows = con.execute("SELECT item.id, item.relpath, item.issue, item.year, item.month FROM item"
                   " JOIN series ON series.id=item.series_id WHERE series.name='Power Unlimited'"
                   " AND item.relpath LIKE '%/jaargangen/%'").fetchall()
by_vol = collections.defaultdict(list)
for r in rows:
    by_vol[parse_path(r["relpath"]).volume].append(r)

changes = 0
for vol in sorted(by_vol):
    items = sorted(by_vol[vol], key=lambda r: int(r["issue"]))
    year = 1992 + vol
    n = len(items)
    months = (list(range(1, 13)) if n == 12 else [1, 2, 3, 4, 5, 6, 7, 9, 10, 11, 12] if n == 11 else [None] * n)
    line = []
    for r, pm in zip(items, months):
        if con.execute("SELECT 1 FROM item_edit WHERE item_id=? AND field='year'", (r["id"],)).fetchone():
            line.append(f"{r['issue']}:edit")
            continue
        _, _, sugg, _ = meta.layers(con, r["id"], r["relpath"])
        cm = sugg.get("month") if sugg.get("year") == year else None
        m = pm or cm
        if (r["year"], r["month"]) != (year, m):
            changes += 1
        line.append(f"{r['issue']}:{m or '-'}")
        if apply:
            meta.set_fields(con, r["id"], {"year": year, "month": m})
    print(vol, year, n, " ".join(line))
if apply:
    con.commit()
print(("applied " if apply else "would change ") + str(changes))
