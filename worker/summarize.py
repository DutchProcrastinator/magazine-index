#!/usr/bin/env python3
"""Issue summaries: sends an issue's OCR text to an LLM and posts the summary back to the app.

Runs on the small scripts host (192.168.0.42) next to cover_vision.py, using homelab-bot's bin/llm.py.
Usage: summarize.py ITEM_ID [ITEM_ID ...] [--force]
       summarize.py --queue   (service mode: claims summary jobs queued in the app, polls every SUMMARY_POLL s)
Env: MAGINDEX_URL (http://192.168.0.44:8080), LLM_DIR (/opt/homelab-bot/bin), SUMMARY_ORDER (codex; comma list, tried in order),
     SUMMARY_TIMEOUT (900 s), SUMMARY_POLL (60 s),
     SUMMARY_BACKOFF (3600 s wait when no model answers; a job fails after 3 such tries),
     SUMMARY_STOP_AFTER (0 = off; exit after that many failed tries in a row, for a one-off run
     that ends at the usage limit), SUMMARY_EXIT_EMPTY (set: exit once nothing is queued),
     SUMMARY_MAX (0 = off; exit after this many issues, failed ones included, to stay under a usage limit). Stdlib only.
"agy" and "grok" in SUMMARY_ORDER are run here, not through llm.py: llm.py passes the text as one argument,
which Linux caps at 128 KiB, so it goes to their stdin instead (AGY_BIN, AGY_MODEL; GROK_BIN = the Cursor
`agent` CLI, GROK_MODEL).
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

URL = os.environ.get("MAGINDEX_URL", "http://192.168.0.44:8080").rstrip("/")
sys.path.insert(0, os.environ.get("LLM_DIR", "/opt/homelab-bot/bin"))
from llm import llm  # noqa: E402

ORDER = os.environ.get("SUMMARY_ORDER", "codex")
TIMEOUT = int(os.environ.get("SUMMARY_TIMEOUT", "900"))
POLL = int(os.environ.get("SUMMARY_POLL", "60"))
BACKOFF = int(os.environ.get("SUMMARY_BACKOFF", "3600"))
STOP_AFTER = int(os.environ.get("SUMMARY_STOP_AFTER", "0"))
MAX = int(os.environ.get("SUMMARY_MAX", "0"))
NO_ANSWER = "no answer from any model"

PROMPT = """The input (stdin) is the OCR text of one magazine issue: {title}.
Pages are marked "=== Page N ===" (N = page number in the scan). OCR errors and ad copy are expected.
For every page number you give, use N from the last "=== Page N ===" marker above the start of the article. Never use the
page number printed in the magazine (in the contents list, a header or a footer): it is often a few pages off from N.
Answer with exactly one JSON object and nothing else:
{{"summary": "<4-6 sentences in English: what this issue covers, its main stories and its era/context>",
"cover_story": "<the main feature, or null>",
"contents": [{{"page": <N from the marker of the first page of the article>, "kind": "feature|review|preview|news|interview|tips|letters|column|other",
  "title": "<title of the article, or of the game, product, book etc. reviewed>", "score": "<review score as printed, or null>", "note": "<one short line>"}}]}}
List every review and preview and the main features, news stories and interviews, in page order.
Skip adverts, the contents page, subscription offers and small news items. Only use what is in the text."""


def http(path, body=None):
    req = urllib.request.Request(URL + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"} if body is not None else {})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def agy(prompt, data, timeout):
    """One agy print-mode turn with prompt and data on stdin; "" on any failure (such as the usage limit)."""
    cmd = [os.environ.get("AGY_BIN", "/root/.local/bin/agy"), "-p=", "--sandbox",
           "--input-format", "stream-json", "--output-format", "stream-json"]
    if os.environ.get("AGY_MODEL"):
        cmd += ["--model", os.environ["AGY_MODEL"]]
    msg = {"event": "user", "message": {"role": "user", "content": f"{prompt}\n\n{data}"}}
    try:
        with tempfile.TemporaryDirectory() as cwd:
            p = subprocess.run(cmd, input=json.dumps(msg) + "\n", capture_output=True, text=True,
                               timeout=timeout, cwd=cwd)
    except (subprocess.TimeoutExpired, OSError) as e:
        print(f"agy failed: {e!r}"[:300], flush=True)
        return ""
    for line in p.stdout.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if event.get("event") == "result":
            result = event.get("result") or {}
            if result.get("status") == "SUCCESS":
                return (result.get("response") or "").strip()
            print(f"agy: {result.get('status')}: {str(result.get('error'))[:300]}", flush=True)
            return ""
    print(f"agy: no result (exit {p.returncode}): {p.stderr.strip()[-300:]}", flush=True)
    return ""


def grok(prompt, data, timeout):
    """One read-only turn of the Cursor agent CLI with a Grok model, all on stdin; "" on any failure."""
    cmd = [os.environ.get("GROK_BIN", "/root/.local/bin/agent"), "-p", "--mode", "ask", "--trust",
           "--output-format", "json", "--model", os.environ.get("GROK_MODEL", "grok-4.7-medium")]
    # Without this it goes looking through the (empty) workspace first, which costs minutes and tokens.
    text = f"{prompt}\nEverything you need is in this message: use no tools and don't look at the workspace.\n\n{data}"
    try:
        with tempfile.TemporaryDirectory() as cwd:
            p = subprocess.run(cmd, input=text, capture_output=True, text=True, timeout=timeout, cwd=cwd)
    except (subprocess.TimeoutExpired, OSError) as e:
        print(f"grok failed: {e!r}"[:300], flush=True)
        return ""
    for line in p.stdout.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict) and event.get("type") == "result":
            if event.get("is_error"):
                print(f"grok: {str(event.get('result'))[:300]}", flush=True)
                return ""
            print(f"grok: usage {json.dumps(event.get('usage'))}", flush=True)
            return (event.get("result") or "").strip()
    print(f"grok: no result (exit {p.returncode}): {(p.stderr or p.stdout).strip()[-300:]}", flush=True)
    return ""


STDIN_BACKENDS = {"agy": agy, "grok": grok}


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
        prompt = PROMPT.format(title=info["title"])
        run = STDIN_BACKENDS.get(model)
        answer = run(prompt, text, TIMEOUT) if run else llm(prompt, text, timeout=TIMEOUT, order=model)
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
    in_a_row = tried = 0
    while True:
        if MAX and tried >= MAX:
            print(f"queue: {tried} issues tried, stopping", flush=True)
            return
        try:
            job = json.loads(http("/api/jobs/summary/next", {}))
        except (urllib.error.URLError, OSError, ValueError) as e:
            print(f"queue: {e}", flush=True)
            time.sleep(POLL)
            continue
        if not job:
            if os.environ.get("SUMMARY_EXIT_EMPTY"):
                print("queue: nothing left, stopping", flush=True)
                return
            time.sleep(POLL)
            continue
        try:
            err = summarize(job["item_id"], bool(job.get("force")))
        except Exception as e:  # noqa: BLE001 - reported on the job
            err = repr(e)
        tried += 1
        in_a_row = in_a_row + 1 if err else 0
        if err == NO_ANSWER:
            try:
                http(f"/api/jobs/{job['job']}/release", {})  # not running while we wait
            except (urllib.error.URLError, OSError) as e:
                print(f"queue: could not release the job: {e}", flush=True)
        stop = STOP_AFTER and in_a_row >= STOP_AFTER
        if stop and err == NO_ANSWER:
            print(f"queue: no answer, {in_a_row} failures in a row, stopping", flush=True)
            return
        if err == NO_ANSWER:
            unanswered[job["job"]] = unanswered.get(job["job"], 0) + 1
            if unanswered[job["job"]] < 3:  # probably a usage limit: try again later
                print(f"{job['item_id']}: {err}, waiting {BACKOFF} s", flush=True)
                time.sleep(BACKOFF)
                continue
        if err:
            print(f"{job['item_id']}: {err}", flush=True)
            try:
                http(f"/api/jobs/{job['job']}/error", {"error": err[:500]})
            except (urllib.error.URLError, OSError) as e:
                print(f"queue: could not report error: {e}", flush=True)
            if stop:  # a limit notice can also come as an ordinary, unusable answer
                print(f"queue: {in_a_row} failures in a row, stopping", flush=True)
                return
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
