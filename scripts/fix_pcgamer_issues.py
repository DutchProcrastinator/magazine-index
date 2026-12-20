"""Issue numbers for PC Gamer UK/USA files named by date only ("PC Gamer 2015-09.pdf").

From 2011 (UK) / 2007 (USA) both publish 13 issues a year: Jan..Dec plus a
Christmas/Holiday issue after December. Anchors: UK January 2017 = #300 (printed
in the PDFs), USA January 2013 = #235 (filenames). Earlier USA issues copy the
number of a filename-numbered copy of the same month, or are interpolated between
two filename anchors when the month gap equals the issue gap.
Text hits ("Issue 300" in the page text, from pdftext.py output) are checked
against the model and printed when they disagree; an item whose text repeats a
different number 3+ times is left alone (e.g. a US issue filed under UK).

Run on the app host as magindex:
  MAGINDEX_DATA=/var/lib/magazine-index .venv/bin/python -I scripts/fix_pcgamer_issues.py [pcg.text.jsonl] [--apply]
"""
import collections
import json
import re
import sys

sys.path.insert(0, "/opt/magazine-index")
from magindex import db, meta  # noqa: E402
from magindex.parse import parse_path  # noqa: E402

MODEL = {"PC Gamer UK": (2011, 2017, 300), "PC Gamer USA": (2007, 2013, 235)}  # from-year, anchor year, Jan issue
HOLIDAY = re.compile(r"christmas|holiday|xmas", re.I)

apply = "--apply" in sys.argv
hits = {}
for a in sys.argv[1:]:
    if a.endswith(".jsonl"):
        for line in open(a):
            d = json.loads(line)
            c = collections.Counter(m.group(1) for t in d.get("pages", {}).values()
                                    for m in re.finditer(r"(?i)\bissue\s*(?:no\.?\s*)?#?\s*(\d{2,3})\b", t))
            if c:
                hits[d["rel"]] = c.most_common(1)[0]

con = db.connect()
changed = 0
for series, (from_year, ay, a_issue) in MODEL.items():
    rows = con.execute("SELECT i.id, i.relpath, i.issue, i.year, i.month, i.kind FROM item i"
                       " JOIN series s ON s.id=i.series_id WHERE s.name=? AND i.missing=0", (series,)).fetchall()
    anchors = {}  # (year, month) -> issue from filenames
    for r in rows:
        p = parse_path(r["relpath"])
        if p.issue and p.issue.isdigit() and r["year"] and r["month"] and not HOLIDAY.search(r["relpath"]):
            anchors.setdefault((r["year"], r["month"]), set()).add(int(p.issue))
    anchors = {k: v.pop() for k, v in anchors.items() if len(v) == 1}
    keys = sorted(anchors)

    def guess(r):
        y, m = r["year"], r["month"]
        if not (y and m) or (r["kind"] not in (None, "regular")):
            return None
        hol = bool(HOLIDAY.search(r["relpath"]))
        if y >= from_year:
            return a_issue + 13 * (y - ay) + (12 if hol else m - 1)
        if hol:
            return None
        if (y, m) in anchors:
            return anchors[(y, m)]
        t = y * 12 + m
        before = [k for k in keys if k[0] * 12 + k[1] < t]
        after = [k for k in keys if k[0] * 12 + k[1] > t]
        if before and after:
            b, a = before[-1], after[0]
            tb, ta = b[0] * 12 + b[1], a[0] * 12 + a[1]
            if anchors[a] - anchors[b] == ta - tb:
                return anchors[b] + (t - tb)
        return None

    bad = 0
    for r in rows:
        if parse_path(r["relpath"]).issue:
            continue
        g = guess(r)
        h = hits.get(r["relpath"])
        if h and g and int(h[0]) != g:
            bad += 1
            print("TEXT DISAGREES", r["relpath"], "text", h, "model", g)
            if h[1] >= 3:  # printed many times: trust the text, leave the item alone
                continue
        if g is None or str(g) == r["issue"]:
            continue
        changed += 1
        if apply:
            meta.set_fields(con, r["id"], {"issue": g})
    print(series, "text mismatches:", bad)
if apply:
    con.commit()
print(("applied " if apply else "would change ") + str(changed))
