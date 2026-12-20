"""Apply high-res cover reads (suggestion data has "hires": true) where they settle a date.

- Item has a year but no month, and the high-res read has the same year plus a month: set the month.
- Power Unlimited items whose year/month disagree with a high-res read: take the read's year and month
  (the position-based months were a guess; high-res reads proved reliable on PU).
Other conflicts are only listed; they stay in /review. Values are stored as manual edits.
Items without a year/issue already get the read's values through the normal metadata layers.

Run on the app host as magindex:
  MAGINDEX_DATA=/var/lib/magazine-index .venv/bin/python -I scripts/apply_hires.py [--apply]
"""
import json
import sys

sys.path.insert(0, "/opt/magazine-index")
from magindex import db, meta  # noqa: E402

apply = "--apply" in sys.argv
con = db.connect()
rows = con.execute(
    "SELECT item.id, item.relpath, item.issue, item.year, item.month, series.name AS series, s.data, s.conflict"
    " FROM suggestion s JOIN item ON item.id=s.item_id JOIN series ON series.id=item.series_id"
    " WHERE s.source='cover' AND json_extract(s.data, '$.hires') AND item.missing=0"
    " ORDER BY series.name, item.id").fetchall()

fill = settle = listed = 0
for r in rows:
    data = json.loads(r["data"])
    cv = meta.cover_values(data)
    y, m = cv["year"], cv["month"]
    label = f"{r['series']} #{r['issue']} ({r['year']}-{r['month']}) {data.get('cover_date')!r}"
    conflict = json.loads(r["conflict"] or "[]")
    change = None
    if r["year"] and r["month"] is None and y == r["year"] and m:
        change = {"month": m}
        fill += 1
    elif r["series"] == "Power Unlimited" and y and m and (y, m) != (r["year"], r["month"]):
        change = {"year": y, "month": m}
        settle += 1
    elif conflict:
        listed += 1
        print(f"  review  {label} conflict={conflict} cover issue={cv['issue']}")
        continue
    if change:
        print(f"  {'set' if apply else 'would set'} {change} on {label}")
        if apply:
            meta.set_fields(con, r["id"], change)
if apply:
    con.commit()
print(f"{len(rows)} high-res reads: {fill} months filled, {settle} PU dates settled, {listed} left for /review"
      + ("" if apply else " (dry run; --apply to store)"))
