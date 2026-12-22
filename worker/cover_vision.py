#!/usr/bin/env python3
"""Cover vision worker: reads magazine covers with an LLM and posts what it finds.

Runs on the small scripts host (192.168.0.42), where the LLM CLIs are logged in, and uses
homelab-bot's bin/llm.py. It pulls items that have a cover thumbnail but no cover suggestion
from the app, sends a few covers per call, and posts the answers back. The app keeps the
filename values and lists disagreements under /review.

Usage: cover_vision.py [--limit N] [--random] [--once]
       cover_vision.py --hires --ids 12,34,... | --ids-file FILE   (re-read chosen items from page 0
       at ~1400 px; replaces their earlier thumbnail read; batch VISION_HIRES_BATCH, default 3)
Env: MAGINDEX_URL (http://192.168.0.44:8080), LLM_DIR (/opt/homelab-bot/bin),
     VISION_ORDER (codex), VISION_BATCH (5), VISION_DAILY_MAX (2000), VISION_PAUSE (3 s)
Stdlib only.
"""
import argparse
import datetime as dt
import json
import os
import re
import sys
import tempfile
import time
import urllib.request

URL = os.environ.get("MAGINDEX_URL", "http://192.168.0.44:8080").rstrip("/")
sys.path.insert(0, os.environ.get("LLM_DIR", "/opt/homelab-bot/bin"))
from llm import llm  # noqa: E402

ORDER = os.environ.get("VISION_ORDER", "codex")
BATCH = int(os.environ.get("VISION_BATCH", "5"))
DAILY_MAX = int(os.environ.get("VISION_DAILY_MAX", "2000"))
PAUSE = float(os.environ.get("VISION_PAUSE", "3"))
STATE = os.environ.get("VISION_STATE", "/var/lib/magazine-vision/state.json")

PROMPT = """You are cataloguing scanned magazine covers (English or Dutch; many are about video games or computers, but any subject occurs).
The attached images are covers, in this order: {ids}.
For each image output exactly one JSON object on its own line, nothing else:
{{"id": <id from the list>, "magazine": "<title as printed>", "issue": <main issue number as integer or null>,
"volume": <integer or null>, "year": <integer or null>, "month": <1-12 or null>,
"cover_date": "<date exactly as printed, or null>", "cover_story": "<main feature, usually the biggest headline>",
"cover_lines": ["<other headlines, short, as printed>"], "language": "en" | "nl" | "other"}}
Only use what is printed on the cover; use null when it is not visible or not readable. Do not guess
dates from the games, products or people shown. For seasonal dates (e.g. "Summer 1995") give the first month of the season."""

HIRES_EXTRA = """
These are high-resolution scans: read the fine print (date line, issue number, "Nummer", "Jaargang",
volume) carefully. "issue" is only the running number of the whole magazine. When the printed number
counts within a volume or year (e.g. "Nummer 08 · Jaargang 13", "Vol. 3 No. 5"), put it in
"issue_in_volume" and set "issue" to null, unless a separate running number is printed too.
Also add "barcode_addon": "<the small 2 or 5 digit number printed beside the barcode, or null>"."""


def http(path, body=None):
    req = urllib.request.Request(URL + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"} if body is not None else {})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def parse_answer(text, ids):
    out = {}
    text = re.sub(r"```(?:json)?", "", text)
    for m in re.finditer(r"\{.*\}", text):  # one object per line
        try:
            obj = json.loads(m.group())
        except ValueError:
            continue
        if isinstance(obj, dict) and obj.get("id") in ids:
            out[obj["id"]] = obj
    return out


def load_state():
    try:
        with open(STATE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_state(st):
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    with open(STATE, "w") as f:
        json.dump(st, f)


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def hires(ids):
    """Re-read the given items from a high-res render of page 0 and post the results."""
    batch = int(os.environ.get("VISION_HIRES_BATCH", "3"))
    done = 0
    todo = list(ids)
    misses = {}
    while todo:
        chunk, todo = todo[:batch], todo[batch:]
        with tempfile.TemporaryDirectory() as tmp:
            paths, got_ids = [], []
            for i in chunk:
                try:
                    data = http(f"/api/vision/hires/{i}")
                except OSError as e:
                    log(f"{i}: no image ({e})")
                    continue
                p = os.path.join(tmp, f"{i}.jpg")
                with open(p, "wb") as f:
                    f.write(data)
                paths.append(p)
                got_ids.append(i)
            if not got_ids:
                continue
            t = time.time()
            answer = llm(PROMPT.format(ids=", ".join(map(str, got_ids))) + HIRES_EXTRA, "", timeout=300,
                         order=ORDER, images=paths)
        if not answer:
            log(f"no answer from {ORDER}, retrying in 120s")
            todo = chunk + todo
            time.sleep(120)
            continue
        got = parse_answer(answer, set(got_ids))
        for i in got_ids:
            if i not in got:
                misses[i] = misses.get(i, 0) + 1
                if misses[i] < 2:
                    todo.append(i)
        if got:
            http("/api/vision/result", {"model": ORDER + "-hires", "hires": True, "results": list(got.values())})
        done += len(got)
        log(f"{len(got)}/{len(got_ids)} read in {time.time() - t:.0f}s (total {done}, left {len(todo)}): "
            + "; ".join(f"{i}: {got[i].get('cover_date')!r} #{got[i].get('issue')}" for i in got))
        time.sleep(PAUSE)
    log(f"done: {done} high-res covers")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0, help="stop after N covers (trial)")
    ap.add_argument("--random", action="store_true", help="random items instead of by id")
    ap.add_argument("--once", action="store_true", help="exit when the queue is empty")
    ap.add_argument("--hires", action="store_true", help="re-read --ids/--ids-file from high-res page 0")
    ap.add_argument("--ids", default="", help="comma-separated item ids (with --hires)")
    ap.add_argument("--ids-file", help="file with item ids, whitespace/comma separated (with --hires)")
    args = ap.parse_args()
    if args.hires:
        raw = args.ids + " " + (open(args.ids_file).read() if args.ids_file else "")
        ids = list(dict.fromkeys(int(x) for x in re.split(r"[\s,]+", raw) if x.isdigit()))
        if not ids:
            sys.exit("--hires needs --ids or --ids-file")
        return hires(ids)

    st = load_state()
    misses = {}      # id -> failed attempts this run
    skip = set()     # ids given up on this run
    done = 0
    backoff = 60
    while True:
        today = dt.date.today().isoformat()
        if st.get("day") != today:
            st = {"day": today, "count": 0}
        if st["count"] >= DAILY_MAX:
            log(f"daily max {DAILY_MAX} reached, sleeping until tomorrow")
            time.sleep(1800)
            continue
        n = BATCH if not args.limit else min(BATCH, args.limit - done)
        if n <= 0:
            break
        q = f"/api/vision/next?n={n}&order={'random' if args.random else 'id'}"
        if skip:
            q += "&skip=" + ",".join(map(str, sorted(skip)))
        try:
            items = json.loads(http(q))
        except OSError as e:
            log("app unreachable:", e)
            time.sleep(300)
            continue
        if not items:
            if args.once or args.limit:
                break
            log("queue empty (covers still being generated?), waiting")
            time.sleep(900)
            continue

        ids = [it["id"] for it in items]
        with tempfile.TemporaryDirectory() as tmp:
            paths = []
            for i in ids:
                p = os.path.join(tmp, f"{i}.webp")
                with open(p, "wb") as f:
                    f.write(http(f"/cover/{i}"))
                paths.append(p)
            t = time.time()
            answer = llm(PROMPT.format(ids=", ".join(map(str, ids))), "", timeout=240, order=ORDER, images=paths)
        if not answer:
            log(f"no answer from {ORDER}, backing off {backoff}s")
            time.sleep(backoff)
            backoff = min(backoff * 2, 3600)
            continue
        backoff = 60
        got = parse_answer(answer, set(ids))
        results = []
        for i in ids:
            if i in got:
                results.append(got[i])
            else:
                misses[i] = misses.get(i, 0) + 1
                if misses[i] >= 2:  # store an empty read so it isn't retried forever
                    results.append({"id": i, "unreadable": True})
                    skip.add(i)
        if results:
            http("/api/vision/result", {"model": ORDER, "results": results})
        done += len(results)
        st["count"] += len(results)
        save_state(st)
        log(f"{len(got)}/{len(ids)} covers read in {time.time() - t:.0f}s (total {done}, today {st['count']})")
        time.sleep(PAUSE)
    log(f"done: {done} covers")


if __name__ == "__main__":
    main()
