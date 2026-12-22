"""Work out the magazine names of World Radio History's stored listing again, after a change to
sites.wrh_name, without reading the site again. Then rebuild /browse and check the series.

Run on the app host as magindex:
  MAGINDEX_DATA=/var/lib/magazine-index .venv/bin/python -I scripts/wrh_rename.py [--apply]
"""
import collections
import sys

sys.path.insert(0, "/opt/magazine-index")
from magindex import db  # noqa: E402
from magindex.sources import browse, catalog, check_series, sites  # noqa: E402

site = sites.SITES["worldradiohistory.com"]
con = catalog.connect()
rows = con.execute("SELECT ident, name FROM web_offer WHERE source=?", (site.NAME,)).fetchall()
con.close()
changed, names = collections.Counter(), collections.Counter()
for r in rows:
    new = sites.wrh_name(r["ident"])
    names[new] += 1
    if new != r["name"]:
        changed[r["name"], new] += 1
print(f"{len(rows)} issues, {len(names)} names (was {len({r['name'] for r in rows})}), {sum(changed.values())} renamed")
into = collections.Counter()
for (_, new), n in changed.items():
    into[new] += n
print("renamed to:", ", ".join(f"{k} ({v})" for k, v in into.most_common()))
if "--apply" in sys.argv:
    site.crawl = lambda s: (catalog.Entry(r["ident"], sites.wrh_name(r["ident"]), catalog.read(sites._stem(r["ident"])))
                            for r in rows)
    print("stored", site.refresh())
    browse.rebuild()
    check_series(db.connect(), [site])
