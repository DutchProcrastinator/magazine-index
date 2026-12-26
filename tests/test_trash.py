import os

import pytest

from magindex import download, scan, trash
from tests.test_download import lib  # noqa: F401  (fixture: EDGE #42 and #55, PC Zone #41)


def item(lib, issue):  # noqa: F811
    return lib.con.execute("SELECT * FROM item WHERE issue=?", (issue,)).fetchone()


def work(lib):  # noqa: F811
    while trash.run_next(lib.con):
        pass
    return lib.con.execute("SELECT * FROM deletion ORDER BY id").fetchall()


def test_delete_and_restore(lib):  # noqa: F811
    it, path = item(lib, "42"), lib.root / "! English/EDGE/1997/EDGE Issue 042 (February 1997).pdf"
    lib.con.execute("INSERT INTO item_edit (item_id, field, value) VALUES (?, 'notes', 'mine')", (it["id"],))
    lib.con.execute("INSERT INTO job (item_id, kind) VALUES (?, 'ocr')", (it["id"],))
    lib.con.execute("INSERT INTO download (source, ident, title, url, series_id, status, relpath)"
                    " VALUES ('archive.org', 'x', 'x', 'x', ?, 'done', ?)", (lib.sid, it["relpath"]))
    assert trash.enqueue(lib.con, [it["id"], it["id"], 999]) == 1 and trash.enqueue(lib.con, [it["id"]]) == 0
    assert path.exists()                                      # the app itself touches nothing
    [d] = work(lib)
    held = lib.root / ".trash" / str(d["id"]) / path.name
    assert d["status"] == "trashed" and held.exists() and not path.parent.exists()   # the empty year folder is gone
    assert item(lib, "42")["missing"] and lib.con.execute("SELECT status FROM job").fetchone()[0] == "cancelled"
    assert lib.con.execute("SELECT status FROM download").fetchone()[0] == "deleted"
    scan.scan_library(lib.con, lib.con.execute("SELECT * FROM library").fetchone())
    assert lib.con.execute("SELECT COUNT(*) FROM item").fetchone()[0] == 3            # scans don't look in the trash
    assert trash.request(lib.con, [d["id"]], "restore") == 1 and work(lib) == []
    back = item(lib, "42")
    assert path.exists() and not held.parent.exists() and back["id"] == it["id"] and not back["missing"]
    assert back["notes"] == "mine" and lib.con.execute("SELECT status FROM download").fetchone()[0] == "done"


def test_purge_and_expiry(lib):  # noqa: F811
    trash.enqueue(lib.con, [item(lib, "42")["id"], item(lib, "55")["id"], item(lib, "41")["id"]])
    rows = work(lib)
    assert not (lib.root / "! English/EDGE").exists() and (lib.root / "! English").exists()   # never a top folder
    assert trash.request(lib.con, [rows[0]["id"]], "purge") == 1
    assert len(work(lib)) == 2 and not (lib.root / ".trash" / str(rows[0]["id"])).exists()
    assert (lib.root / trash.LOG_NAME).read_text() == f"{lib.root / rows[0]['relpath']}\n"
    lib.con.execute("UPDATE deletion SET trashed_at=datetime('now', '-31 days') WHERE id=?", (rows[1]["id"],))
    trash.expire(lib.con, 0)
    assert len(work(lib)) == 2
    trash.expire(lib.con, 30)
    assert [r["id"] for r in work(lib)] == [rows[2]["id"]]


def test_failures_keep_the_file(lib, monkeypatch):  # noqa: F811
    it = item(lib, "42")
    path = lib.root / it["relpath"]
    real = os.rename

    def denied(*a):
        raise PermissionError(13, "Permission denied")
    monkeypatch.setattr(os, "rename", denied)
    trash.enqueue(lib.con, [it["id"]])
    [d] = work(lib)
    assert d["status"] == "failed" and "permission" in d["error"] and path.exists() and not item(lib, "42")["missing"]
    monkeypatch.setattr(os, "rename", real)
    path.write_bytes(b"something else entirely")               # changed since it was listed
    trash.enqueue(lib.con, [it["id"]])
    [d] = work(lib)
    assert "changed" in d["error"] and path.exists()
    assert trash.request(lib.con, [d["id"]], "purge") == 0 and trash.request(lib.con, [d["id"]], "dismiss") == 1
    assert trash.count(lib.con) == 0 and path.exists()


def test_restore_never_overwrites(lib):  # noqa: F811
    it = item(lib, "42")
    path = lib.root / it["relpath"]
    trash.enqueue(lib.con, [it["id"]])
    [d] = work(lib)
    path.parent.mkdir()
    path.write_bytes(b"new scan")
    trash.request(lib.con, [d["id"]], "restore")
    [d] = work(lib)
    assert d["status"] == "trashed" and "taken its place" in d["error"] and path.read_bytes() == b"new scan"


def test_continues_after_a_crash(lib):  # noqa: F811
    it = item(lib, "42")
    trash.enqueue(lib.con, [it["id"]])
    d = lib.con.execute("SELECT * FROM deletion").fetchone()
    hold = lib.root / ".trash" / str(d["id"])
    hold.mkdir(parents=True)
    os.rename(lib.root / it["relpath"], hold / os.path.basename(it["relpath"]))      # moved, but not written down
    [d] = work(lib)
    assert d["status"] == "trashed" and item(lib, "42")["missing"]


def test_routes(lib, monkeypatch):  # noqa: F811
    TestClient = pytest.importorskip("fastapi.testclient").TestClient
    monkeypatch.setenv("MAGINDEX_NO_RUNNER", "1")
    from magindex import app
    monkeypatch.setattr(app, "con", lambda: lib.con)

    async def settle(seconds=4):
        work(lib)
        return True
    monkeypatch.setattr(app, "_settle", settle)
    c = TestClient(app.app, follow_redirects=False)
    a, b, z = (item(lib, n)["id"] for n in ("42", "55", "41"))
    zone = item(lib, "41")["series_id"]
    assert "Trash (" not in c.get("/").text and "trash is empty" in c.get("/trash").text
    assert ": 2 issues, " in c.get(f"/series/{lib.sid}", follow_redirects=True).text
    evil = {"origin": "https://evil.example"}
    for url, data in ((f"/item/{a}/delete", {}), ("/series/delete", {"id": lib.sid}), ("/trash", {"purge": "1"}),
                      ("/items/bulk", {"id": a, "delete": 1})):
        assert c.post(url, data=data, headers=evil).status_code == 403
    assert trash.count(lib.con) == 0
    r = c.post(f"/item/{a}/delete", headers={"origin": "http://testserver"})
    assert r.headers["location"] .startswith("/series/") and "Trash (1)" in c.get("/").text
    assert "isn’t in the library" in c.get(f"/item/{a}").text and "Restore" in c.get("/trash").text
    r = c.post("/items/bulk", data={"id": [b], "delete": 1}, headers={"referer": f"/series/{lib.sid}"})
    assert r.headers["location"] == "/?lib=1"                  # the last one: nothing left on the series page
    assert c.post("/series/delete", data={"id": zone}).headers["location"] == "/?lib=1" and item(lib, "41")["missing"]
    held = ",".join(str(r["id"]) for r in lib.con.execute("SELECT id FROM deletion WHERE item_id IN (?,?)", (a, z)))
    c.post("/trash", data={"restore": held})
    assert not item(lib, "42")["missing"] and not item(lib, "41")["missing"] and item(lib, "55")["missing"]
    c.post("/trash", data={"purge": str(lib.con.execute("SELECT id FROM deletion").fetchone()[0])})
    assert trash.count(lib.con) == 0
    lib.con.execute("UPDATE library SET kind='books'")
    assert c.post("/series/delete", data={"id": zone}).status_code == 400 and trash.count(lib.con) == 0


def test_deleted_download_can_be_fetched_again(lib):  # noqa: F811
    offer = dict(ident="x", file="", title="Edge 42", url="u", issue="42", volume=None, year=1997, month=2, region=None)
    assert download._add(lib.con, "archive.org", offer, lib.sid)
    lib.con.execute("UPDATE download SET status='done', relpath=?", (item(lib, "42")["relpath"],))
    assert download.listing(lib.con)[0]["item_id"]
    trash.enqueue(lib.con, [item(lib, "42")["id"]])
    work(lib)
    [d] = download.listing(lib.con)
    assert d["status"] == "deleted" and not d["item_id"]
    assert download._add(lib.con, "archive.org", offer, lib.sid)
