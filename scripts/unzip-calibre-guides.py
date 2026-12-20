#!/usr/bin/env python3
"""Unpack the Calibre Strategy Guide Project zips (one PDF each) in place.

For every <name>.zip holding exactly one PDF: write <name>.pdf next to it (via a
.part file, never overwriting), check its size and %PDF header, then move the
zip into a quarantine folder outside the library roots. Moves are logged to
! Magazines/sort-moves.tsv. Run on the Proxmox host (the LXCs mount read-only).

usage: unzip-calibre-guides.py [--dry-run]
"""
import os
import shutil
import sys
import time
import zipfile

ROOT = "/media/External-6TB"
SRC = f"{ROOT}/! Guides/Calibre Strategy Guide Project/Guides"
QUAR = f"{ROOT}/! Quarantine/Calibre Strategy Guide Project zips"
LOG = f"{ROOT}/! Magazines/sort-moves.tsv"


def retry(fn, *a):
    for i in range(5):
        try:
            return fn(*a)
        except OSError:
            if i == 4:
                raise
            time.sleep(2)


def main(dry):
    zips = sorted(f for f in os.listdir(SRC) if f.lower().endswith(".zip"))
    os.makedirs(QUAR, exist_ok=True)
    t0, done, total_mb = time.time(), 0, 0
    for n, z in enumerate(zips, 1):
        zpath, pdf = os.path.join(SRC, z), os.path.join(SRC, z[:-4] + ".pdf")
        with zipfile.ZipFile(zpath) as zf:
            files = [i for i in zf.infolist() if not i.is_dir()]
            if len(files) != 1 or not files[0].filename.lower().endswith(".pdf"):
                print(f"[{n}/{len(zips)}] SKIP {z}: not a single PDF", flush=True)
                continue
            info = files[0]
            if os.path.exists(pdf):
                print(f"[{n}/{len(zips)}] SKIP {z}: {os.path.basename(pdf)} exists", flush=True)
                continue
            if dry:
                print(f"[{n}/{len(zips)}] would extract {info.filename} -> {os.path.basename(pdf)}")
                continue
            part = pdf + ".part"
            with zf.open(info) as src, open(part, "wb") as dst:
                shutil.copyfileobj(src, dst, 4 << 20)
        with open(part, "rb") as f:
            ok = f.read(5) == b"%PDF-" and os.path.getsize(part) == info.file_size
        if not ok:
            os.remove(part)
            print(f"[{n}/{len(zips)}] FAILED {z}: bad size/header", flush=True)
            continue
        ts = time.mktime(info.date_time + (0, 0, -1))
        os.utime(part, (ts, ts))
        retry(os.rename, part, pdf)
        qz = os.path.join(QUAR, z)
        if os.path.exists(qz):
            print(f"[{n}/{len(zips)}] KEPT zip {z}: already in quarantine", flush=True)
        else:
            retry(shutil.move, zpath, qz)
            with open(LOG, "a") as log:
                log.write(f"{zpath}\t{qz}\n")
        done += 1
        total_mb += info.file_size / 1e6
        el = time.time() - t0
        eta = el / n * (len(zips) - n) / 60
        print(f"[{n}/{len(zips)}] {info.file_size/1e6:7.1f} MB | {total_mb/el:5.1f} MB/s, ETA {eta:4.0f} min | {z} ok", flush=True)
    print(f"done: {done} extracted of {len(zips)}", flush=True)


if __name__ == "__main__":
    main("--dry-run" in sys.argv)
