"""Fill dates (and whole issue numbers) for series whose filenames lack them.

Sources: printed dates found in the PDFs' text layers (cover/masthead pages),
checked against issues whose filenames carry dates. Stored as manual edits
(meta.set_fields), so a value equal to the automatic one adds no edit.

Run on the app host as magindex:
  MAGINDEX_DATA=/var/lib/magazine-index .venv/bin/python -I scripts/fix_dates.py [--apply]
"""
import re
import sys

sys.path.insert(0, "/opt/magazine-index")
from magindex import db, meta  # noqa: E402
from magindex.parse import parse_path  # noqa: E402


def add_months(y, m, k):
    t = y * 12 + m - 1 + k
    return t // 12, t % 12 + 1


# ---- Computer Gaming World ----
# Bimonthly volumes 1-5 (1981-85), cgw_V.N files: (whole issue, year, month)
CGW_VOL = {
    (1, 1): (1, 1981, 11),
    (2, 1): (2, 1982, 2), (2, 2): (3, 1982, 4), (2, 3): (4, 1982, 5), (2, 4): (5, 1982, 7),
    (2, 5): (6, 1982, 9), (2, 6): (7, 1982, 11),
    (3, 1): (8, 1983, 2), (3, 2): (9, 1983, 4), (3, 3): (10, 1983, 5), (3, 4): (11, 1983, 7),
    (3, 5): (12, 1983, 10), (3, 6): (13, 1983, 12),
    (4, 1): (14, 1984, 2), (4, 2): (15, 1984, 4), (4, 3): (16, 1984, 6), (4, 4): (17, 1984, 8),
    (4, 5): (18, 1984, 10), (4, 6): (19, 1984, 12),
    (5, 1): (20, 1985, 2), (5, 2): (21, 1985, 4), (5, 3): (22, 1985, 6), (5, 4): (23, 1985, 9),
    (5, 5): (24, 1985, 11),
}
# Whole numbers 25-42 (1986-87, some double issues), then monthly from #43 (January 1988) to #268.
CGW_NUM = {25: (1986, 1), 26: (1986, 3), 27: (1986, 4), 28: (1986, 5), 29: (1986, 6), 30: (1986, 8),
           31: (1986, 10), 32: (1986, 11), 33: (1986, 12), 34: (1987, 1), 35: (1987, 3), 36: (1987, 4),
           37: (1987, 5), 38: (1987, 6), 39: (1987, 8), 40: (1987, 10), 41: (1987, 11), 42: (1987, 12)}
for n in range(43, 73):
    CGW_NUM[n] = add_months(1988, 1, n - 43)
CGW_NUM[73] = (1990, 7)   # July/August 1990
CGW_NUM[74] = (1990, 9)
for n in range(75, 269):
    CGW_NUM[n] = add_months(1990, 10, n - 75)

# ---- others: series -> issue -> (year, month) ----
OTHER = {
    "PC Zone": {1: (1993, 4), 20: (1994, 11), 41: (1996, 8)},
    "SCROLL": {1: (2011, 3), 2: (2011, 5), 3: (2011, 9), 4: (2011, 12), 5: (2012, 3), 6: (2012, 6),
               7: (2012, 9), 8: (2013, 1), 9: (2013, 3), 10: (2013, 6), 11: (2014, 1), 12: (2015, 1)},
    "Nintendo Power": {260: (2010, 11)},
    "Nintendo Magazine System": {1: (1993, 10)},
}


def wanted(series, relpath, issue):
    fname = relpath.rsplit("/", 1)[-1]
    if series == "Computer Gaming World":
        if m := re.fullmatch(r"cgw_(\d)\.(\d)\.pdf", fname):
            n, y, mo = CGW_VOL[(int(m.group(1)), int(m.group(2)))]
            return {"issue": str(n), "volume": int(m.group(1)), "year": y, "month": mo}
        if issue and issue.isdigit() and int(issue) in CGW_NUM and "Reprint" not in fname:
            y, mo = CGW_NUM[int(issue)]
            return {"year": y, "month": mo}
        return None
    if issue and issue.isdigit() and int(issue) in OTHER.get(series, {}):
        y, mo = OTHER[series][int(issue)]
        return {"year": y, "month": mo}
    return None


apply = "--apply" in sys.argv
con = db.connect()
rows = con.execute("SELECT item.id, item.relpath, item.issue, item.volume, item.year, item.month,"
                   " series.name AS series FROM item JOIN series ON series.id=item.series_id"
                   " WHERE series.name IN (?,?,?,?,?)", ("Computer Gaming World", *OTHER)).fetchall()
changed = 0
for r in rows:
    w = wanted(r["series"], r["relpath"], r["issue"])
    if not w:
        continue
    cur = {f: r[f] for f in w}
    if {f: str(v) for f, v in cur.items()} == {f: str(v) for f, v in w.items()}:
        continue
    # A filename date wins; a cover-read year (often misread) does not.
    if parse_path(r["relpath"]).year not in (None, w["year"]):
        print("CONFLICT (kept)", r["relpath"], cur, w)
        continue
    changed += 1
    print(r["relpath"].rsplit("/", 1)[-1], cur, "->", w)
    if apply:
        meta.set_fields(con, r["id"], w)
if apply:
    con.commit()
print(("applied " if apply else "would change ") + str(changed))
