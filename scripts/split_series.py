#!/usr/bin/env python3
"""One-off (2026-12-22): give magazines that shared a folder with another one their own folder.

Usage: python3 -I scripts/split_series.py [--apply]   (library root: ~/mnt/6tb/! Magazines)
Never overwrites; every move is logged to sort-moves.tsv. Run a scan afterwards: it recognises moved files.
"""
import os
import re
import sys
import time

ROOT = os.path.expanduser("~/mnt/6tb/! Magazines")
RULES = [   # folder, file name starts with, new folder
    ("Game Players", r"Game Players Nintendo Guide ", "Game Players Nintendo Guide"),
    ("Game Players", r"Game Players PC Entertainment ", "Game Players PC Entertainment"),
    ("Game Players", r"Game Players Sega Guide ", "Game Players Sega Guide"),
    ("Dreamcast Magazine", r"Dreamcast Monthly ", "Dreamcast Monthly"),
    ("PLAY", r"play \(UK\) ", "Play (UK)"),
    ("PlayStation Pro", r"PlayStation Plus ", "PlayStation Plus"),
    ("PlayStation Pro", r"PlayStation Solutions ", "PlayStation Solutions"),
    ("Video Games", r"Video Games Player ", "Video Games Player"),
]


def move(old, new):
    for attempt in range(5):   # renames on the rclone mount can fail for a moment
        if os.path.lexists(new):
            if os.path.lexists(old):
                raise SystemExit(f"already there, stopped: {new}")
            return   # an earlier attempt did succeed
        try:
            return os.rename(old, new)
        except OSError as e:
            print(f"  {e}, trying again", flush=True)
            time.sleep(2 * (attempt + 1))
    raise SystemExit(f"couldn't move {old}")


apply, total = "--apply" in sys.argv, 0
for folder, start, new in RULES:
    src, dst = (os.path.join(ROOT, "! English", f) for f in (folder, new))
    names = sorted(n for n in os.listdir(src) if re.match(start, n, re.I))
    print(f"{folder} -> {new}: {len(names)}", flush=True)
    total += len(names)
    if not apply:
        there = {n.lower() for n in os.listdir(dst)} if os.path.isdir(dst) else set()
        print("  in the way:", [n for n in names if n.lower() in there])
        continue
    os.makedirs(dst, exist_ok=True)
    for n in names:
        old, target = os.path.join(src, n), os.path.join(dst, n)
        move(old, target)
        with open(os.path.join(ROOT, "sort-moves.tsv"), "a", encoding="utf-8") as log:
            log.write(f"{old}\t{target}\n")
print(total, "files", "moved" if apply else "to move (dry run)")
