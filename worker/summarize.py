#!/usr/bin/env python3
"""Issue summaries: sends an issue's OCR text to an LLM and posts the summary back to the app.

Runs on the small scripts host (192.168.0.42) next to cover_vision.py, using homelab-bot's bin/llm.py.
Usage: summarize.py ITEM_ID [ITEM_ID ...] [--force]
       summarize.py --queue   (service mode: claims summary jobs queued in the app, polls every SUMMARY_POLL s)
Env: MAGINDEX_URL (http://192.168.0.44:8080), LLM_DIR (/opt/homelab-bot/bin), SUMMARY_ORDER (codex,claude: tried in order),
     SUMMARY_TIMEOUT (900 s), SUMMARY_POLL (60 s),
     SUMMARY_BACKOFF (3600 s wait when no model answers; a job fails after 3 such tries). Stdlib only.
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

URL = os.environ.get("MAGINDEX_URL", "http://192.168.0.44:8080").rstrip("/")
sys.path.insert(0, os.environ.get("LLM_DIR", "/opt/homelab-bot/bin"))
from llm import llm  # noqa: E402

ORDER = os.environ.get("SUMMARY_ORDER", "codex,claude")
TIMEOUT = int(os.environ.get("SUMMARY_TIMEOUT", "900"))
POLL = int(os.environ.get("SUMMARY_POLL", "60"))
BACKOFF = int(os.environ.get("SUMMARY_BACKOFF", "3600"))
NO_ANSWER = "no answer from any model"

PROMPT = """The input (stdin) is the OCR text of one issue of a video game / computer magazine: {title}.
Pages are marked "=== Page N ===" (N = page number in the scan). OCR errors and ad copy are expected.
Answer with exactly one JSON object and nothing else:
{{"summary": "<4-6 sentences in English: what this issue covers, its main stories and its era/context>",
"cover_story": "<the main feature, or null>",
"contents": [{{"page": <N of the first page of the article>, "kind": "feature|review|preview|news|interview|tips|letters|column|other",
  "title": "<game or article title>", "score": "<review score as printed, or null>", "note": "<one short line>"}}]}}
List every review and preview and the main features, news stories and interviews, in page order.
Skip adverts, the contents page, subscription offers and small news items. Only use what is in the text."""


def http(path, body=None):
    req = urllib.request.Request(URL + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"} if body is not None else {})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def parse(text):
    text = re.sub(r"```(?:json)?", "", text)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        return None
    try:
        obj = json.loads(text[start:end + 1])
    except ValueError:
        return None
    return obj if isinstance(obj, dict) and obj.get("summary") else None


def summarize(item_id, force=False):
    """Summarise one item; returns None on success, else the reason it was skipped/failed."""
    info = json.loads(http(f"/api/text/{item_id}?info=1"))
    if info["has_summary"] and not force:
        print(f"{item_id}: already summarised (use --force)")
        return None
    if not info["pages"]:
        return "no OCR text yet"
    text = http(f"/api/text/{item_id}").decode()
    t0 = time.time()
    for model in ORDER.split(","):  # one at a time, to record which model wrote the summary
        answer = llm(PROMPT.format(title=info["title"]), text, timeout=TIMEOUT, order=model)
        if answer:
            break
    else:
        return NO_ANSWER
    data = parse(answer)
    if not data:
        return f"no usable answer after {time.time() - t0:.0f} s: {answer[:300]!r}"
    http(f"/api/summary/{item_id}", {"data": data, "model": model})
    print(f"{item_id}: {len(text)} chars in, {len(data.get('contents') or [])} contents entries, {time.time() - t0:.0f} s",
          flush=True)
    return None


def queue_loop():
    unanswered = {}  # job id -> tries without any model answering
    while True:
        try:
            job = json.loads(http("/api/jobs/summary/next"))
        except (urllib.error.URLError, OSError, ValueError) as e:
            print(f"queue: {e}", flush=True)
            time.sleep(POLL)
            continue
        if not job:
            time.sleep(POLL)
            continue
        try:
            err = summarize(job["item_id"], bool(job.get("force")))
        except Exception as e:  # noqa: BLE001 - reported on the job
            err = repr(e)
        if err == NO_ANSWER:
            unanswered[job["job"]] = unanswered.get(job["job"], 0) + 1
            if unanswered[job["job"]] < 3:  # probably a usage limit: the app re-queues the claimed job later
                print(f"{job['item_id']}: {err}, waiting {BACKOFF} s", flush=True)
                time.sleep(BACKOFF)
                continue
        if err:
            print(f"{job['item_id']}: {err}", flush=True)
            try:
                http(f"/api/jobs/{job['job']}/error", {"error": err[:500]})
            except (urllib.error.URLError, OSError) as e:
                print(f"queue: could not report error: {e}", flush=True)
        else:  # already summarised: the summary POST was skipped, so close the job explicitly
            http(f"/api/jobs/{job['job']}/done", {})


def main(argv):
    if "--queue" in argv:
        queue_loop()
        return
    force = "--force" in argv
    ids = [int(a) for a in argv if a.isdigit()]
    if not ids:
        sys.exit(__doc__)
    for i in ids:
        try:
            err = summarize(i, force)
            if err:
                print(f"{i}: {err}")
        except urllib.error.URLError as e:
            print(f"{i}: {e}")


if __name__ == "__main__":
    main(sys.argv[1:])
