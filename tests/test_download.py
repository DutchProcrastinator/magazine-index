import hashlib
import io
import os
import urllib.error
from types import SimpleNamespace

import pytest

from magindex import db, download, scan, sources
from magindex.sources import archive_org, ocr_text

PDF = b"%PDF-1.4 " + b"x" * 5000
texts = []   # what serve() was asked the OCR text for


class Response(io.BytesIO):
    def __init__(self, data, status=200, start=0, cut=None):
        super().__init__(data[start:cut])
        self.status = status
        self.headers = {"Content-Length": str(len(data) - start)}
        if status == 206:
            self.headers["Content-Range"] = f"bytes {start}-{len(data) - 1}/{len(data)}"


@pytest.fixture
def lib(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(db, "CACHE_DIR", tmp_path / "cache")
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "data" / "t.sqlite")
    monkeypatch.setattr(download, "QUIET", "")
    monkeypatch.setattr(download, "KEEP_FREE", 0)
    monkeypatch.setattr(download, "RETRY_PAUSE", 0)
    root = tmp_path / "lib"
    for rel in ("! English/EDGE/1997/EDGE Issue 042 (February 1997).pdf", "! English/EDGE/1998/EDGE-055-FEB-1998.pdf",
                "! English/PC Zone/PC Zone Issue 041 (August 1996).cbz"):
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_bytes(rel.encode())
    db.init()
    con = db.connect()
    con.execute("DELETE FROM library WHERE id>1")
    con.execute("UPDATE library SET root=?", (str(root),))
    con.commit()
    scan.scan_library(con, con.execute("SELECT * FROM library").fetchone())
    sid = con.execute("SELECT id FROM series WHERE name='EDGE'").fetchone()[0]
    return SimpleNamespace(con=con, root=root, sid=sid)


def offer(lib, *titles, sid=None):
    offers = [o for t in titles for o in archive_org.offers_from({"identifier": t.replace(" ", "_"), "title": t}, "EDGE",
                                                                 lambda i: [])]
    sources.store(lib.con, archive_org.NAME, sid or lib.sid, offers)
    return [(archive_org.NAME, o.ident, o.file) for o in offers]


def serve(monkeypatch, *responses, data=PDF, md5=None, name="scan.pdf"):
    """Each response is called with the requested offset."""
    calls, todo = [], list(responses) or [lambda off: Response(data)]
    monkeypatch.setattr(archive_org, "pick_file", lambda *a: {
        "name": name, "size": len(data), "md5": md5 or hashlib.md5(data).hexdigest()})

    def open_file(ident, file, offset=0):
        calls.append(offset)
        return todo.pop(0)(offset)
    monkeypatch.setattr(archive_org, "open_file", open_file)
    monkeypatch.setattr(ocr_text, "take_one", lambda con, item_id, ident, remote: texts.append((item_id, remote["name"])) or 1)
    return calls


def last(lib):
    return lib.con.execute("SELECT * FROM download ORDER BY id DESC").fetchone()


def test_download_files_and_indexes(lib, monkeypatch):
    picks = offer(lib, "Edge Issue 43 (March 1997)")
    assert download.enqueue(lib.con, lib.sid, picks) == 1
    assert download.enqueue(lib.con, lib.sid, picks) == 0
    serve(monkeypatch)
    texts.clear()
    assert download.run_next(lib.con)
    rel = "! English/EDGE/1997/EDGE Issue 043 (March 1997).pdf"
    assert (last(lib)["status"], last(lib)["relpath"], last(lib)["error"]) == ("done", rel, None)
    assert (lib.root / rel).read_bytes() == PDF
    assert os.listdir(lib.root / "! English/EDGE/1997") and not list(lib.root.rglob(".*"))
    item = lib.con.execute("SELECT * FROM item WHERE relpath=?", (rel,)).fetchone()
    assert (item["series_id"], item["issue"], item["year"], item["month"]) == (lib.sid, "43", 1997, 3)
    assert texts == [(item["id"], "scan.pdf")]
    assert sources.compare(lib.con, lib.sid)["missing"] == []
    assert rel in (lib.root / download.LOG_NAME).read_text()
    assert not list(download.part_dir().iterdir())
    assert not download.run_next(lib.con)
    assert download.listing(lib.con)[0]["item_id"] == item["id"]
    stats = scan.scan_library(lib.con, lib.con.execute("SELECT * FROM library").fetchone())
    assert (stats["new"], stats["updated"]) == (0, 0)


def test_resumes_after_a_broken_connection(lib, monkeypatch):
    download.enqueue(lib.con, lib.sid, offer(lib, "Edge Issue 43 (March 1997)"))
    calls = serve(monkeypatch, lambda off: Response(PDF, cut=1000), lambda off: Response(PDF, 206, off))
    download.run_next(lib.con)
    assert calls == [0, 1000] and last(lib)["status"] == "done"
    assert (lib.root / last(lib)["relpath"]).read_bytes() == PDF


def test_server_that_ignores_the_offset(lib, monkeypatch):
    download.enqueue(lib.con, lib.sid, offer(lib, "Edge Issue 43 (March 1997)"))
    serve(monkeypatch, lambda off: Response(PDF, cut=1000), lambda off: Response(PDF))
    download.run_next(lib.con)
    assert (lib.root / last(lib)["relpath"]).read_bytes() == PDF


def test_failures_leave_the_library_alone(lib, monkeypatch):
    download.enqueue(lib.con, lib.sid, offer(lib, "Edge Issue 43 (March 1997)"))
    before = sorted(lib.root.rglob("*"))

    def refuse(off):
        raise urllib.error.HTTPError("u", 403, "Forbidden", {}, None)
    for args, error in ((dict(md5="0" * 32), "damaged"), (dict(data=b"<html>" * 100), "not a real pdf")):
        serve(monkeypatch, **args)
        download.run_next(lib.con)
        assert last(lib)["status"] == "error" and error in last(lib)["error"]
        assert not list(download.part_dir().iterdir())
        assert download.retry(lib.con, last(lib)["id"])
    calls = serve(monkeypatch, refuse)
    download.run_next(lib.con)
    assert "403" in last(lib)["error"] and calls == [0]
    assert sorted(lib.root.rglob("*")) == before


def test_never_overwrites(lib, monkeypatch):
    download.enqueue(lib.con, lib.sid, offer(lib, "Edge Issue 43 (March 1997)"))
    there = lib.root / "! English/EDGE/1997/edge issue 043 (march 1997).PDF"   # NTFS ignores case
    there.write_bytes(b"mine")
    serve(monkeypatch)
    download.run_next(lib.con)
    assert "already exists" in last(lib)["error"] and there.read_bytes() == b"mine"
    assert len(list(there.parent.iterdir())) == 2


def test_cancel_while_running(lib, monkeypatch):
    download.enqueue(lib.con, lib.sid, offer(lib, "Edge Issue 43 (March 1997)"))

    def cancel_midway(off):
        download.cancel(lib.con, last(lib)["id"])
        return Response(PDF)
    serve(monkeypatch, cancel_midway)
    download.run_next(lib.con)
    assert last(lib)["status"] == "cancelled" and last(lib)["relpath"] is None
    download.clean_parts(lib.con)
    assert not list(download.part_dir().iterdir())


def test_quiet_hours(lib, monkeypatch):
    download.enqueue(lib.con, lib.sid, offer(lib, "Edge Issue 43 (March 1997)"))
    at = lambda h, m: (2026, 12, 22, h, m, 0, 0, 0, 0)
    monkeypatch.setattr(download, "QUIET", "03:00-06:00")
    assert [download.quiet_until(at(*t)) for t in ((2, 59), (3, 0), (5, 59), (6, 0))] == [None, "06:00", "06:00", None]
    monkeypatch.setattr(download, "QUIET", "23:00-06:00")
    assert [download.quiet_until(at(*t)) for t in ((22, 0), (23, 30), (1, 0), (6, 0))] == [None, "06:00", "06:00", None]
    monkeypatch.setattr(download, "quiet_until", lambda now=None: "06:00")
    assert not download.run_next(lib.con) and last(lib)["status"] == "queued"
    assert "06:00" in download.overview(lib.con)["note"]


def test_unmounted_library(lib, monkeypatch):
    download.enqueue(lib.con, lib.sid, offer(lib, "Edge Issue 43 (March 1997)"))
    serve(monkeypatch)
    lib.con.execute("UPDATE library SET root=?", (str(lib.root / "empty"),))
    download.run_next(lib.con)
    assert "not found" in last(lib)["error"] and not (lib.root / "empty").exists()


def test_folder_and_name(lib):
    zone = lib.con.execute("SELECT id FROM series WHERE name='PC Zone'").fetchone()[0]
    assert download.folder(lib.con, lib.sid, 1999) == "! English/EDGE/1999"
    assert download.folder(lib.con, lib.sid, None) == "! English/EDGE"
    assert download.folder(lib.con, zone, 1999) == "! English/PC Zone"
    row = dict(issue="5", volume=2, year=1990, month=None, title="x")
    assert download.file_name("Zero: the Mag", row, "a/B.CBR") == "Zero the Mag Vol. 2 Issue 005 (1990).cbr"
    row = dict(issue=None, volume=None, year=None, month=None, title="Edge_Preview.pdf")
    assert download.file_name("EDGE", row, "a.pdf") == "Edge Preview.pdf"


def test_year_between():
    items = [dict(issue=str(n), year=y) for n, y in ((40, 1997), (42, 1997), (50, 1998), (0, None))]
    at = lambda n, **kw: download.year_between(items, dict(dict(issue=n, volume=None, year=None), **kw))
    assert (at("41"), at("45"), at("51"), at("41", volume=2), at("45", year=2001)) == (1997, None, None, None, 2001)


def test_best_offer():
    o = lambda size: {"source": "archive.org", "size": size}
    assert download.best_offer([o(5), o(2**29), o(2**31)]) == o(2**29)
    assert download.best_offer([o(2**33), o(2**31), o(None)]) == o(None)


@pytest.mark.parametrize("file,name,other", [
    ("070.pdf", "Power Unlimited", False),
    ("sub/YourSinclair-087.pdf", "Your Sinclair", False),
    ("EGM_012 (July 1990).cbz", "Electronic Gaming Monthly", False),
    ("Edge-119.pdf", "EDGE", False),
    ("AtariUserIssue3july1985.cbr", "Atari User", False),
    ("Ahoy! - 04 (1984-04).pdf", "RETRO", True),
    ("Retro Gamer 04 (01-2013).pdf", "RETRO", True),
    ("4 Wheel Thunder (2000)(U).cbr", "RETRO", True),
    ("Compute_Gazette_Issue_44_1987_Feb.pdf", "COMPUTE!", True),
])
def test_names_other(file, name, other):
    assert sources.names_other(file, name) == other


def test_pick_file(monkeypatch):
    f = lambda name, source="original", **kw: {"name": name, "source": source, "size": "10", "md5": "m", **kw}

    def pick(files, file="", issue="13", year=None, month=None):
        monkeypatch.setattr(archive_org, "_get", lambda url: {"result": files})
        return archive_org.pick_file("x", file, "EDGE", issue, None, year, month)["name"]
    assert pick([f("a.cbz"), f("a.pdf"), f("a_text.pdf", "derivative"), f("a_jp2.zip", "derivative")]) == "a.pdf"
    assert pick([f("a.cbz"), f("a.pdf", "derivative")]) == "a.cbz"
    assert pick([f("a_images.zip"), f("a.pdf", "derivative"), f("a_text.pdf", "derivative")]) == "a.pdf"
    assert pick([f("Edge 012.pdf"), f("Edge 013.pdf")]) == "Edge 013.pdf"
    assert pick([f("s/1.pdf"), f("s/2.pdf")], file="s/2.pdf") == "s/2.pdf"
    for files, kw in (([f("one.pdf"), f("two.pdf")], {}), ([f("a.pdf", private="true")], {}), ([f("1.pdf")], {"file": "9.pdf"})):
        with pytest.raises(LookupError):
            pick(files, **kw)


# ---------- picks from /find and /browse ----------

@pytest.fixture
def listed(lib, monkeypatch):
    from magindex.sources import find, index
    ix = index.connect()
    doc = lambda ident, title, **kw: {"identifier": ident, "title": title, **kw}
    index.upsert(ix, [doc("e43", "Edge Issue 43 (March 1997)"), doc("e42", "Edge 042 (February 1997)"),
                      doc("k1", "Kijk 1985-03", language="dut", item_size=10), doc("k1b", "Kijk Maart 1985", item_size=20),
                      doc("k2", "Kijk 1985-04"), doc("ks", "Kijk Special 3 1985"), doc("set", "Kijk Jaargang 1986"),
                      doc("w1", "Radio Week January 4, 1930"), doc("w2", "Radio Week January 11, 1930")], 1)
    ix.commit()
    ix.close()
    monkeypatch.setattr(find, "_cache", {})
    monkeypatch.setattr(archive_org, "files", lambda i: [("Kijk 1986-01.pdf", 5), ("Kijk 1986-02.pdf", 6), ("Panorama 12.pdf", 7)])

    def gone(ident):
        raise LookupError("not at archive.org")
    monkeypatch.setattr(archive_org, "doc_of", gone)
    return lambda name, *idents, language="English": download.enqueue_offers(
        lib.con, [i if isinstance(i, tuple) else (archive_org.NAME, i, "") for i in idents], name, language)


def test_new_magazine(lib, listed, monkeypatch):
    (lib.root / "! Dutch").mkdir()
    r = listed("Kijk", "k1", "k1b", "k2", "nope", language="Dutch")
    assert (r["queued"], r["name"], r["new"]) == (2, "Kijk", True)
    assert ["another copy" in s or "not at" in s for s in r["skipped"]] == [True, True]
    assert listed("Kijk", "k1b", language="Dutch")["queued"] == 0
    serve(monkeypatch, *[lambda off: Response(PDF)] * 2)
    assert "Kijk" in download.listing(lib.con)[0]["label"]
    assert download.run_next(lib.con) and download.run_next(lib.con)
    rows = lib.con.execute("SELECT * FROM download ORDER BY id").fetchall()
    assert [(r["status"], r["relpath"]) for r in rows] == [
        ("done", "! Dutch/Kijk/Kijk (March 1985).pdf"), ("done", "! Dutch/Kijk/Kijk (April 1985).pdf")]
    series = lib.con.execute("SELECT * FROM series WHERE name='Kijk'").fetchone()
    assert series["language"] == "Dutch" and {r["series_id"] for r in rows} == {series["id"]}
    r = listed("kijk", "k1", "ks", language="Dutch")   # now an ordinary series
    assert (r["queued"], r["name"], r["new"]) == (1, "Kijk", False) and "already" in r["skipped"][0]
    serve(monkeypatch)
    download.run_next(lib.con)
    assert last(lib)["relpath"] == "! Dutch/Kijk/Kijk Special 3 1985.pdf"   # not "Issue 003"


def test_picks_for_an_existing_series(lib, listed):
    r = listed("The Edge", "e43", "e42")
    assert (r["queued"], r["name"], last(lib)["series_id"]) == (1, "EDGE", lib.sid)
    for name, language in (("", "English"), ("..", "English"), ("1997", "English"), ("Kijk", "German")):
        with pytest.raises(ValueError):
            listed(name, "k1", language=language)


def test_weeklies_and_sets(lib, listed, monkeypatch):
    assert listed("Radio Week", "w1", "w2")["queued"] == 2
    serve(monkeypatch, *[lambda off: Response(PDF)] * 2)
    assert download.run_next(lib.con) and download.run_next(lib.con)
    assert sorted(p.name for p in (lib.root / "! English/Radio Week").iterdir()) == [
        "Radio Week (11 January 1930).pdf", "Radio Week (4 January 1930).pdf"]
    from magindex.sources import find
    s = find.list_set(lib.con, "set")
    assert [(o.year, o.month, st) for o, st in s["rows"]] == [(1986, 1, "new"), (1986, 2, "new"), (1986, None, "other")]
    assert listed("Kijk", (archive_org.NAME, "set", "Kijk 1986-02.pdf"), (archive_org.NAME, "set", "x.pdf"))["queued"] == 1
    assert (last(lib)["file"], last(lib)["month"]) == ("Kijk 1986-02.pdf", 2)


def test_new_magazine_needs_the_library_disk(lib, listed, monkeypatch):
    listed("Kijk", "k1", language="Dutch")   # there is no "! Dutch" here
    serve(monkeypatch)
    download.run_next(lib.con)
    assert "not found" in last(lib)["error"] and not (lib.root / "! Dutch").exists()
    assert download.retry(lib.con, last(lib)["id"])


def test_added_language_gets_its_folder(lib, listed, monkeypatch):
    from magindex import languages
    languages.enable(lib.con, ["German"])
    assert listed("Kijk", "k1", language="German")["queued"] == 1
    serve(monkeypatch, lambda off: Response(PDF))
    download.run_next(lib.con)
    assert last(lib)["relpath"].startswith("! German/Kijk/") and (lib.root / "! German").is_dir()


def ends():
    import struct
    import zipfile
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("001.jpg", b"x" * 9000)
    seven = b"7z\xbc\xaf\x27\x1c\x00\x04" + b"\0" * 4 + struct.pack("<QQ", 9000, 100) + b"\0" * 4 + b"x" * 9100
    return {"pdf": b"%PDF-1.4\n" + b"x" * 9000 + b"\n%%EOF\n", "cbz": buf.getvalue(), "cb7": seven,
            "cbr": b"Rar!\x1a\x07\x00" + b"x" * 9000 + b"\xc4\x3d\x7b\x00\x40\x07\x00"}


@pytest.mark.parametrize("ext", ["pdf", "cbz", "cb7", "cbr"])
def test_cut_off_without_a_known_size(lib, monkeypatch, ext):
    data = ends()[ext]

    def unsized(cut):
        def respond(off):
            r = Response(data, cut=cut)
            r.headers = {}
            return r
        return respond
    download.enqueue(lib.con, lib.sid, offer(lib, "Edge Issue 43 (March 1997)"))
    for cut, status in ((len(data) - 50, "error"), (None, "done")):
        serve(monkeypatch, unsized(cut))
        monkeypatch.setattr(archive_org, "pick_file", lambda *a: {"name": f"scan.{ext}", "size": None, "md5": None})
        download.run_next(lib.con)
        assert last(lib)["status"] == status, last(lib)["error"]
        if status == "error":
            assert "cut off" in last(lib)["error"] and not list(download.part_dir().iterdir())
            download.retry(lib.con, last(lib)["id"])
    assert (lib.root / last(lib)["relpath"]).read_bytes() == data


def test_finished_downloads_leave_the_list_but_are_remembered(lib):
    download.enqueue(lib.con, lib.sid, offer(lib, "Edge Issue 43 (March 1997)"))
    def ended(status, ago):
        lib.con.execute("UPDATE download SET status=?, finished_at=datetime('now', ?)", (status, ago))
        return len(download.listing(lib.con))
    assert [ended("done", "-2 hours"), ended("done", "-2 days"), ended("deleted", "-2 days"),
            ended("error", "-2 days"), ended("error", "-90 days")] == [1, 0, 0, 1, 1]
    assert download.remove_failed(lib.con, "download", last(lib)["id"]) == 1
    assert download.listing(lib.con) == [] and last(lib)["status"] == "removed"
