"""Search for missing issues on request, from the gaps pages: the same look-up as the weekly check.

archive.org is asked live, so this finds what was added since that check. The smaller sites are searched in their
stored listings (`catalog.py`): reading those again takes up to hours. Runs in a thread of the app, one magazine at
a time; the state is kept in memory, so a restart of the app ends a search (what was found is stored).
"""
import threading
from collections import deque

from .. import db, download, meta
from . import archive_org, compare, find, library_series, look_up

MAX_FAILURES = 3        # in a row: then the site is left alone for the rest of the search

_lock = threading.Lock()
_queue = deque()        # series ids
_found = {}             # series id -> the offers (source, ident, file) of its new issues
_state = {"running": False, "total": 0, "done": 0, "current": None, "new": [], "counts": {}, "errors": [], "stopped": False}


def _by_gaps(con, rows) -> list[int]:
    """Magazines with missing numbers first."""
    def complete(s):
        return not meta.series_gaps(con.execute(
            "SELECT issue, volume, year, kind FROM item WHERE series_id=? AND missing=0", (s["id"],)).fetchall())["missing"]
    return [s["id"] for s in sorted(rows, key=complete)]


def start(con, library_id: int | None = None, series_id: int | None = None) -> None:
    """Queue one magazine (ahead of the others) or a whole library; starts searching if that isn't going on yet."""
    rows = library_series(con)
    if series_id:
        ids = [s["id"] for s in rows if s["id"] == series_id]
    else:
        ids = _by_gaps(con, [s for s in rows if library_id in (None, s["library_id"])])
    with _lock:
        if not _state["running"]:
            _queue.clear()
            _found.clear()
            _state.update(total=0, done=0, current=None, new=[], counts={}, errors=[], stopped=False)
        current = (_state["current"] or {}).get("id")
        added = [i for i in ids if i not in _queue and i != current]
        _state["total"] += len(added)
        if series_id and ids and ids[0] != current:
            if ids[0] in _queue:
                _queue.remove(ids[0])
            _queue.appendleft(ids[0])
        else:
            _queue.extend(added)
        if _queue and not _state["running"]:
            _state["running"] = True
            threading.Thread(target=_run, daemon=True).start()


def stop() -> None:
    """Ends after the magazine that is being looked up."""
    with _lock:
        if _state["running"]:
            _queue.clear()
            _state["stopped"] = True


def status() -> dict:
    with _lock:
        waiting = list(_queue) + ([_state["current"]["id"]] if _state["current"] else [])
        return {**_state, "new": list(_state["new"]), "counts": dict(_state["counts"]), "errors": list(_state["errors"]),
                "waiting": waiting}


def found(con, series_id: int | None = None) -> dict:
    """What can be downloaded of the new issues of the last search: {series id: [offers]}. Looked up again each time,
    so issues that were queued since are left out."""
    with _lock:
        new = {i: set(keys) for i, keys in _found.items() if series_id in (None, i)}
    out = {i: download.takeable(con, i, only=keys) for i, keys in new.items()
           if con.execute("SELECT 1 FROM series WHERE id=?", (i,)).fetchone()}
    return {i: offers for i, offers in out.items() if offers}


def _run() -> None:
    con, failures = None, {}
    try:
        con = db.connect()
        while True:
            with _lock:
                if not _queue:
                    _state.update(running=False, current=None)
                    return
                series_id = _queue.popleft()
                _state["current"] = {"id": series_id, "name": ""}
            _one(con, series_id, failures)
            with _lock:
                _state["done"] += 1
    except Exception as e:  # noqa: BLE001 - show it on the page instead of dying silently
        with _lock:
            _queue.clear()
            _state["errors"].append(f"The search stopped: {e!r}")
            _state.update(running=False, current=None)
    finally:
        if con:
            con.close()


def _one(con, series_id: int, failures: dict) -> None:
    s = con.execute("SELECT * FROM series WHERE id=?", (series_id,)).fetchone()
    if not s:       # deleted in the meantime
        return
    with _lock:
        _state["current"] = {"id": series_id, "name": s["name"]}
    before = compare(con, series_id)["missing"]
    # Sources can be switched off during a search. The stored listings first: they take no time.
    for name in sorted(find.enabled(con), key=lambda n: n == archive_org.NAME):
        if failures.get(name, 0) >= MAX_FAILURES:
            continue
        try:
            with archive_org.hurry():
                look_up(con, s, find.SOURCES[name])
            failures[name] = 0
        except Exception as e:  # noqa: BLE001 - the other sites can still answer
            con.rollback()
            failures[name] = failures.get(name, 0) + 1
            gave_up = " Not asked again in this search." if failures[name] == MAX_FAILURES else ""
            with _lock:
                _state["errors"].append(f"{s['name']}: {name} failed: {str(e) or type(e).__name__}.{gave_up}")
    after = compare(con, series_id)["missing"]
    fresh = _fresh(before, after)
    with _lock:
        _state["counts"][series_id] = len(after)
        if fresh:
            _state["new"].append({"id": series_id, "name": s["name"], "count": len(fresh)})
            _found.setdefault(series_id, set()).update((o["source"], o["ident"], o["file"]) for offers in fresh for o in offers)


def _fresh(before, after) -> list:
    """The issues (their offers) that weren't offered before. A label can change when another site adds the date, so also look at
    the offers themselves."""
    labels = {label for label, _ in before}
    known = {(o["source"], o["ident"], o["file"]) for _, offers in before for o in offers}
    return [offers for label, offers in after
            if label not in labels and not any((o["source"], o["ident"], o["file"]) in known for o in offers)]
