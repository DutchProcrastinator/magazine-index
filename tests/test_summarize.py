"""The summary worker's own way of calling Grok (no network, a fake `agent`)."""
import importlib.util
import json
import sys
import types
from pathlib import Path

import pytest


@pytest.fixture
def worker(monkeypatch):
    monkeypatch.setitem(sys.modules, "llm", types.SimpleNamespace(llm=lambda *a, **k: ""))
    path = Path(__file__).parent.parent / "worker" / "summarize.py"
    spec = importlib.util.spec_from_file_location("summarize_worker", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def fake_agent(tmp_path, monkeypatch, body):
    f = tmp_path / "agent"
    f.write_text(f"#!{sys.executable}\nimport json, sys\n{body}\n")
    f.chmod(0o755)
    monkeypatch.setenv("GROK_BIN", str(f))


def test_grok_gets_a_long_text_on_stdin(worker, tmp_path, monkeypatch):
    fake_agent(tmp_path, monkeypatch, "t = sys.stdin.read()\n"
               "print(json.dumps({'type': 'result', 'is_error': False, 'result': json.dumps({'summary': str(t.count('x'))})}))")
    answer = worker.grok("Q", "x" * 300_000, 20)
    assert int(worker.parse(answer)["summary"]) >= 300_000


def test_grok_failures_count_as_no_answer(worker, tmp_path, monkeypatch):
    fake_agent(tmp_path, monkeypatch, "print(json.dumps({'type': 'result', 'is_error': True, 'result': 'limit'}))")
    assert worker.grok("Q", "text", 20) == ""
    fake_agent(tmp_path, monkeypatch, "sys.exit('usage limit reached')")
    assert worker.grok("Q", "text", 20) == ""


def test_words_before_the_json_are_ignored(worker):
    assert worker.parse("Let me read it." + json.dumps({"summary": "s"}))["summary"] == "s"


def test_jobs_are_claimed_with_a_post(worker, monkeypatch):
    bodies = []
    monkeypatch.setattr(worker, "MAX", 1)
    monkeypatch.setattr(worker, "http", lambda path, body=None: bodies.append((path, body)) or b'{"job": 1, "item_id": 7}')
    monkeypatch.setattr(worker, "summarize", lambda i, force=False: None)
    worker.queue_loop()
    assert bodies[0] == ("/api/jobs/summary/next", {})


def test_queue_stops_at_the_cap(worker, monkeypatch):
    calls = []
    monkeypatch.setattr(worker, "MAX", 2)
    monkeypatch.setattr(worker, "http", lambda path, body=None: calls.append(path) or b'{"job": 1, "item_id": 7}')
    monkeypatch.setattr(worker, "summarize", lambda i, force=False: "bad answer")
    worker.queue_loop()
    assert calls.count("/api/jobs/summary/next") == 2


@pytest.mark.parametrize("err", ["no usable answer after 3 s: 'limit reached'", "no answer from any model"])
def test_queue_stops_after_failures_in_a_row(worker, monkeypatch, err):
    calls, results = [], iter([err, None, err, err, err])
    monkeypatch.setattr(worker, "STOP_AFTER", 3)
    monkeypatch.setattr(worker, "BACKOFF", 0)
    monkeypatch.setattr(worker, "http", lambda path, body=None: calls.append(path) or b'{"job": 1, "item_id": 7}')
    monkeypatch.setattr(worker, "summarize", lambda i, force=False: next(results))
    worker.queue_loop()
    assert calls.count("/api/jobs/summary/next") == 5
    assert calls[-1] in ("/api/jobs/1/error", "/api/jobs/1/release")  # not left running


def test_feeder_order_depth_and_cap(tmp_path, monkeypatch):
    from magindex import db, jobs
    monkeypatch.setattr(db, "DATA_DIR", tmp_path)
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "t.sqlite")
    db.init()
    con = db.connect()
    con.execute("INSERT INTO series (library_id, name) VALUES (1, 'ACE'), (1, 'EDGE')")
    for i in range(1, 10):
        con.execute("INSERT INTO item (library_id, series_id, relpath, title, size, mtime, phash)"
                    " VALUES (1, ?, ?, 't', 1, 0, 'x')", (1 if i < 6 else 2, f"{i}.pdf"))
        if i != 9:  # 9 has no text yet
            con.execute("INSERT INTO item_ocr (item_id, status, chars) VALUES (?, 'done', 10)", (i,))
    con.commit()
    path = Path(__file__).parent.parent / "scripts" / "feed_summaries.py"
    spec = importlib.util.spec_from_file_location("feed_summaries", path)
    feeder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(feeder)
    seen = set()
    assert feeder.feed(con, 6, ["EDGE"], seen) == [6, 7, 8, 1, 2]
    assert feeder.feed(con, 6, ["EDGE"], seen) == []  # queue is full
    for i in (6, 7):
        jobs.finish(con, jobs.pending(con, i)["summary"]["id"], "failed")
    assert feeder.feed(con, 6, ["EDGE"], seen) == [3]  # up to the cap; failed ones don't come back
    assert not feeder.done(con, seen)  # issues left and jobs waiting
    con.execute("UPDATE job SET status='done'")
    con.commit()
    assert not feeder.done(con, seen)  # 4 and 5 were never queued
    assert feeder.done(con, seen | {4, 5})


def test_queue_exits_when_empty(worker, monkeypatch):
    monkeypatch.setenv("SUMMARY_EXIT_EMPTY", "1")
    monkeypatch.setattr(worker, "http", lambda path, body=None: b"{}")
    worker.queue_loop()  # returns


def test_prompt_asks_for_the_marker_number(worker):
    prompt = worker.PROMPT.format(title="T")
    assert '=== Page N ===' in prompt and "Never use the\npage number printed" in prompt
