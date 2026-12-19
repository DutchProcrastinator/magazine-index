#!/usr/bin/env python3
"""Cover vision worker: reads magazine covers with an LLM and posts what it finds.

Runs on the small scripts host (192.168.0.42), where the LLM CLIs are logged in, and uses
homelab-bot's bin/llm.py. It pulls items that have a cover thumbnail but no cover suggestion
from the app, sends a few covers per call, and posts the answers back. The app keeps the
filename values and lists disagreements under /review.

Usage: cover_vision.py [--limit N] [--random] [--once]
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

PROMPT = """You are cataloguing scanned video game and computer magazine covers (English or Dutch).
The attached images are covers, in this order: {ids}.
For each image output exactly one JSON object on its own line, nothing else:
{{"id": <id from the list>, "magazine": "<title as printed>", "issue": <main issue number as integer or null>,
"volume": <integer or null>, "year": <integer or null>, "month": <1-12 or null>,
"cover_date": "<date exactly as printed, or null>", "cover_story": "<main feature, usually the big game>",
"cover_lines": ["<other headlines, short, as printed>"], "language": "en" | "nl" | "other"}}
Only use what is printed on the cover; use null when it is not visible or not readable. Do not guess
dates from the games shown. For seasonal dates (e.g. "Summer 1995") give the first month of the season."""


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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0, help="stop after N covers (trial)")
    ap.add_argument("--random", action="store_true", help="random items instead of by id")
    ap.add_argument("--once", action="store_true", help="exit when the queue is empty")
    args = ap.parse_args()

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
