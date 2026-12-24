"""Delete the scans that were marked "remove" on /duplicates. Shows them first; --apply deletes.

Usage: python3 -I scripts/apply_duplicates.py APP_URL LIBRARY_ROOT [--apply]
  APP_URL       e.g. http://192.168.0.44:8080
  LIBRARY_ROOT  the Magazines library as this computer sees it, e.g. ~/mnt/6tb/'! Magazines'
Each delete is logged in LIBRARY_ROOT/sort-deletes.tsv. A scan is skipped when its size differs from the
index or when no kept copy is there."""
import json
import os
import sys
import urllib.request


def main(argv):
    apply = "--apply" in argv
    args = [a for a in argv if a != "--apply"]
    if len(args) != 2:
        sys.exit(__doc__)
    root = os.path.abspath(os.path.expanduser(args[1]))
    with urllib.request.urlopen(args[0].rstrip("/") + "/api/duplicates/remove", timeout=60) as r:
        rows = json.load(r)
    freed = skipped = 0
    for row in rows:
        path = os.path.join(root, *row["relpath"].split("/"))
        kept = [k for k in row["keep"] if os.path.isfile(os.path.join(root, *k.split("/")))]
        if not os.path.isfile(path) or os.path.getsize(path) != row["size"] or not kept or row["relpath"] in kept:
            print("SKIP  ", row["relpath"])
            skipped += 1
            continue
        print("delete" if apply else "would delete", row["relpath"], f"({row['size'] / 2**20:.0f} MB)\n       keep", kept[0])
        if apply:
            os.remove(path)
            with open(os.path.join(root, "sort-deletes.tsv"), "a", encoding="utf-8") as log:
                log.write(path + "\n")
        freed += row["size"]
    print(f"{len(rows) - skipped} scans, {freed / 2**30:.1f} GB{'' if apply else ' (dry run, use --apply)'}, {skipped} skipped")


if __name__ == "__main__":
    main(sys.argv[1:])
