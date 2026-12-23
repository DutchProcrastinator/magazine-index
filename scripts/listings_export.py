"""Collect listings that were read on the PC (each site in its own MAGINDEX_DATA folder) into one file for listings_import.py.

python3 scripts/listings_export.py CRAWL_DIR OUT.sqlite SITE...     (CRAWL_DIR/SITE/sources.sqlite)
"""
import os
import sqlite3
import sys

crawls, out = sys.argv[1:3]
if os.path.exists(out):
    os.remove(out)
o = sqlite3.connect(out)
o.executescript("CREATE TABLE web_offer (source,ident,name,key,title,issue,volume,year,month,language); CREATE TABLE state (key,value);")
for s in sys.argv[3:]:
    c = sqlite3.connect(f"file:{crawls}/{s}/sources.sqlite?mode=ro", uri=True)
    st = c.execute("SELECT key,value FROM state WHERE key=?", (f"web:{s}",)).fetchall()
    rows = c.execute("SELECT source,ident,name,key,title,issue,volume,year,month,language FROM web_offer WHERE source=?", (s,)).fetchall()
    if not st or not rows:
        print("SKIPPED (not finished)", s)
        continue
    o.executemany("INSERT INTO web_offer VALUES (?,?,?,?,?,?,?,?,?,?)", rows)
    o.executemany("INSERT INTO state VALUES (?,?)", st)
    print(f"{len(rows):6} {s}")
o.commit()
print(o.execute("SELECT COUNT(*) FROM web_offer").fetchone()[0], "in total")
