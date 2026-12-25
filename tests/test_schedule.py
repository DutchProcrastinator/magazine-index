import json

import pytest

from magindex import db, schedule

A, B, C = "a" * 32, "b" * 32, "c" * 32


def entry(at, message, run, unit="magazine-sources.service"):
    return {"__REALTIME_TIMESTAMP": str(at * 1000000), "MESSAGE": message, "INVOCATION_ID": run, "UNIT": unit}


SYSTEMD = [   # newest first, as with journalctl -r
    entry(900, "Starting magazine-sources.service - x...", C),
    entry(560, "Failed to start magazine-sources.service - x.", B),
    entry(560, "magazine-sources.service: Failed with result 'exit-code'.", B),
    entry(500, "Starting magazine-sources.service - x...", B),
    entry(130, "Finished magazine-sources.service - x.", A),
    entry(130, "magazine-sources.service: Deactivated successfully.", A),
    entry(100, "Starting magazine-sources.service - x...", A)]


@pytest.fixture
def systemd(monkeypatch):
    """systemctl and journalctl; .state is that of magazine-sources.service."""
    class S:
        state, calls, installed = "activating", [], ("magazine-sources",)

    def out(*cmd):
        S.calls.append(cmd)
        if cmd[0] == "systemctl":
            return "\n\n".join(
                f"Id={u}\nLoadState=loaded\nActiveState={'active' if u.endswith('timer') else S.state}"
                + ("\nNextElapseUSecRealtime=@1000000" if u.endswith("timer") else "")
                for u in cmd if u.startswith(S.installed))
        lines = SYSTEMD if "_PID=1" in cmd else [entry(101, "<b>EDGE</b>: 3 offered", A), entry(102, [255, 72, 105], A)]
        return "\n".join(map(json.dumps, lines)) + "\nnot json\n"
    monkeypatch.setattr(schedule, "_out", out)
    return S


def test_runs_and_how_they_ended(systemd):
    assert [(r["id"], r["state"], r["started"], r["ended"]) for r in schedule.runs("sources")] == [
        (C, "running", 900, None), (B, "failed", 500, 560), (A, "done", 100, 130)]
    systemd.state = "inactive"
    assert schedule.runs("sources")[0]["state"] == "interrupted"


def test_stopped_by_hand_is_no_failure_and_does_not_hide_a_run(systemd, monkeypatch):
    unit = "magazine-source-ocr.service"
    hand = "magazine-ocr-import.service"
    monkeypatch.setitem(schedule.JOBS, "sources", (*schedule.JOBS["sources"][:3], ("magazine-sources", "magazine-ocr-import")))
    monkeypatch.setattr(schedule, "_journal", lambda *a: [dict(e, at=int(e["__REALTIME_TIMESTAMP"]) / 1e6) for e in (
        entry(203, f"Stopped {unit} - x.", B, unit), entry(203, f"{unit}: Failed with result 'signal'.", B, unit),
        entry(200, f"Starting {unit} - x...", B, unit), entry(100, f"Started {hand} - x.", A, hand))])
    units = {hand: {"ActiveState": "active"}}
    assert [r["state"] for r in schedule.runs("sources", units=units)] == ["stopped", "running"]
    systemd.installed = ("magazine-sources", "magazine-ocr-import")
    assert schedule.overview()[0]["last"]["id"] == A


def test_only_installed_timers_are_listed(systemd):
    row, = schedule.overview()
    assert (row["name"], row["next"], row["on"], row["last"]["state"]) == ("sources", 1000000, True, "running")


def test_job_started_by_another_has_the_next_run_of_that_one(systemd):
    systemd.installed = ("magazine-source-index", "magazine-source-ocr.service")
    assert [(r["name"], r["next"]) for r in schedule.overview()] == [("source-index", 1000000), ("source-ocr", 1000000)]
    systemd.installed = ("magazine-source-ocr.service",)
    assert schedule.overview() == []


def test_without_systemd(monkeypatch):
    monkeypatch.setattr(schedule.subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(FileNotFoundError()))
    assert schedule.overview() == [] and schedule.runs("scan") == []


def test_pages(systemd, tmp_path, monkeypatch):
    TestClient = pytest.importorskip("fastapi.testclient").TestClient
    monkeypatch.setenv("MAGINDEX_NO_RUNNER", "1")
    monkeypatch.setattr(db, "DATA_DIR", tmp_path)
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "t.sqlite")
    db.init()
    con = db.connect()
    from magindex import app
    monkeypatch.setattr(app, "con", lambda: con)
    c = TestClient(app.app)
    page = c.get("/jobs").text
    assert "Missing issues" in page and "st-running" in page and "/jobs/log/sources" in page
    log = c.get(f"/jobs/log/sources?run={A}").text
    assert "&lt;b&gt;EDGE&lt;/b&gt;: 3 offered" in log and "took 30 s" in log and log.index("Hi") < log.index("EDGE&lt;")
    before = len(systemd.calls)
    assert c.get("/jobs/log/ssh").status_code == 404 and len(systemd.calls) == before   # only our own jobs
    assert c.get(f"/jobs/log/sources?run={'d' * 32}").status_code == 404
    assert not any("d" * 32 in " ".join(call) for call in systemd.calls)
