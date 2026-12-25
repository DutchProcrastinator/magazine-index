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
