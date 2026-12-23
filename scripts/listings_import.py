"""On LXC 305, as magindex: replace the listings of the sites in the file, rebuild the browser, compare with the library.

python listings_import.py FILE     (PYTHONPATH=/opt/magazine-index, MAGINDEX_DATA and MAGINDEX_CACHE set)
"""
import sqlite3
import sys
import time

from magindex import db
from magindex.sources import browse, catalog, check_series
from magindex.sources.sites import SITES
n = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True)
names = [r[0] for r in n.execute("SELECT DISTINCT source FROM web_offer")]
assert set(names) <= set(SITES), set(names) - set(SITES)
con = catalog.connect()
with con:
    for s in names:
        con.execute("DELETE FROM web_offer WHERE source=?", (s,))
    con.executemany("INSERT INTO web_offer (source,ident,name,key,title,issue,volume,year,month,language) VALUES (?,?,?,?,?,?,?,?,?,?)",
                    n.execute("SELECT * FROM web_offer").fetchall())
    con.executemany("INSERT INTO state (key,value) VALUES (?,?) ON CONFLICT (key) DO UPDATE SET value=excluded.value", n.execute("SELECT * FROM state").fetchall())
print(len(names), "sites,", con.execute("SELECT COUNT(*) FROM web_offer").fetchone()[0], "issues in all listings", flush=True)
con.close()
t = time.time()
browse.rebuild()
print(f"browser rebuilt ({time.time()-t:.0f}s)", flush=True)
db.init()
print("failures:", check_series(db.connect(), [SITES[s] for s in names]), f"({time.time()-t:.0f}s)")
