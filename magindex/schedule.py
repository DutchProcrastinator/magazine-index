"""The scheduled jobs (systemd timers) and the logs of their runs, for /jobs.

Read-only: timers from `systemctl show`, runs and logs from the journal. The service needs the group
systemd-journal for the latter. Only the units in JOBS can be read. Without systemd the list is empty.
"""
import json
import subprocess

# name: (title, how often, what it does, units). The timer has the name of the first unit; the others are runs by hand.
JOBS = {
    "scan": ("Library scan", "Every hour", "Finds new, moved and removed files and makes their covers.",
             ("magazine-scan",)),
    "source-index": ("archive.org index", "Every night", "Updates the list of magazines on archive.org that Find and"
                     " Browse search.", ("magazine-source-index",)),
    "source-catalog": ("Smaller sites", "Every week", "Reads the listings of the smaller sites that are due again.",
                       ("magazine-source-catalog",)),
    "sources": ("Missing issues", "Every week", "Looks up which issues you lack and where they can be found (Gaps).",
                ("magazine-sources",)),
    "source-ocr": ("Text from archive.org", "Every night, after the index", "Takes over the OCR text of issues whose file there is the"
                   " same as yours.", ("magazine-source-ocr", "magazine-ocr-import")),
}
# Jobs without a timer of their own: another job starts them when it has succeeded (OnSuccess= in its service).
AFTER = {"source-ocr": "source-index"}
MAX_LINES = 5000


def _out(*cmd) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=15).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def _journal(*args) -> list[dict]:
    """Entries as {field: value}, with MESSAGE as text and `at` in seconds."""
    entries = []
    for line in _out("journalctl", "--no-pager", "-q", "-o", "json", *args).splitlines():
        try:
            e = json.loads(line)
            e["at"] = int(e["__REALTIME_TIMESTAMP"]) / 1e6
        except (ValueError, KeyError):
            continue
        m = e.get("MESSAGE")
        e["MESSAGE"] = bytes(m).decode("utf-8", "replace") if isinstance(m, list) else m or ""   # bytes: not UTF-8
        entries.append(e)
    return entries


def _units(names) -> dict[str, dict]:
    """systemctl's properties by unit name."""
    found = {}
    for block in _out("systemctl", "show", "--timestamp=unix", "-p", "Id,LoadState,ActiveState,NextElapseUSecRealtime",
                      *names).split("\n\n"):
        p = dict(line.split("=", 1) for line in block.splitlines() if "=" in line)
        if "Id" in p:
            found[p["Id"]] = p
    return found


def _group(entries, active) -> list[dict]:
    """Runs, newest first, from what systemd itself logged about the units (newest first)."""
    by_id = {}
    for e in entries:
        if e.get("INVOCATION_ID"):
            by_id.setdefault(e["INVOCATION_ID"], []).append(e)
    result, newest = [], set()
    for ident, lines in by_id.items():
        unit = lines[0].get("UNIT", "")
        said = [e["MESSAGE"].removeprefix(unit + ": ") for e in lines]
        if any(s.startswith(("Stopping ", "Stopped ")) for s in said):   # also logs "Failed with result 'signal'"
            state = "stopped"
        elif any(s.startswith("Failed ") for s in said):
            state = "failed"
        elif any(s.startswith(("Finished ", "Deactivated successfully")) for s in said):
            state = "done"
        elif unit in active and unit not in newest:
            state = "running"
        else:
            state = "interrupted"   # such as a reboot
        newest.add(unit)
        ended = lines[0]["at"] if state not in ("running", "interrupted") else None
        result.append({"id": ident, "state": state, "started": lines[-1]["at"], "ended": ended})
    return sorted(result, key=lambda r: -r["started"])


def runs(name, limit=10, units=None) -> list[dict]:
    names = [u + ".service" for u in JOBS[name][3]]
    units = _units(names) if units is None else units
    active = {n for n in names if units.get(n, {}).get("ActiveState") in ("active", "activating", "deactivating")}
    # systemd writes up to about six lines per run; the oldest run may be cut off, so read one more.
    entries = _journal("-r", "-n", str(8 * (limit + 1)), *(a for n in names for a in ("-u", n)), "_PID=1")
    return _group(entries, active)[:limit]


def overview() -> list[dict]:
    """All jobs with their next and last run; empty where the timers aren't installed."""
    units = _units([f"{j[3][0]}.timer" for j in JOBS.values()] + [f"{u}.service" for j in JOBS.values() for u in j[3]])
    rows = []
    for name, (title, often, about, own) in JOBS.items():
        timer = units.get(JOBS[AFTER.get(name, name)][3][0] + ".timer", {})
        if any(u.get("LoadState") != "loaded" for u in (timer, units.get(own[0] + ".service", {}))):
            continue
        recent = runs(name, 5, units)
        at = timer.get("NextElapseUSecRealtime", "").removeprefix("@")
        rows.append({"name": name, "title": title, "often": often, "about": about,
                     "next": int(at) if at.isdigit() else None, "on": timer.get("ActiveState") == "active",
                     "last": next((r for r in recent if r["state"] == "running"), recent[0] if recent else None)})
    return rows


def log(run_id) -> list[dict]:
    """The last MAX_LINES lines of one run, oldest first. Take run_id from runs()."""
    return _journal("-n", str(MAX_LINES), "--output-fields=MESSAGE", f"_SYSTEMD_INVOCATION_ID={run_id}", "+",
                    f"INVOCATION_ID={run_id}")
