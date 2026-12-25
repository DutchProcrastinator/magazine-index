from magindex.scan import walk


def test_walk_skips_gamefaqs(tmp_path):
    for rel in ["A/Mag Issue 1.cbz", "Gamespot_Gamefaqs_TXTs/x.7z", "B/FF9 - GameFAQs.zip", "C/notes.txt"]:
        f = tmp_path / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(b"x")
    assert [rel for _, rel in walk(str(tmp_path))] == ["A/Mag Issue 1.cbz"]


def test_jp2_page_served_as_jpeg(tmp_path):
    import io, json, zipfile
    from PIL import Image, features
    import pytest
    from magindex import pages
    if not features.check("jpg_2000"):
        pytest.skip("no JPEG 2000 support")
    buf = io.BytesIO()
    Image.new("RGB", (40, 60), "red").save(buf, "JPEG2000")
    z = tmp_path / "book.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("book_jp2/0001.jp2", buf.getvalue())
    names = pages._zip_pages(str(z))
    assert names == ["book_jp2/0001.jp2"]
    data, mime = pages.get_page({"format": "zip", "page_count": 1, "pages": json.dumps(names)}, str(z), 0)
    assert mime == "image/jpeg" and data[:2] == b"\xff\xd8"


def _scan_db(tmp_path, monkeypatch):
    import importlib
    from magindex import db, scan
    monkeypatch.setenv("MAGINDEX_DATA", str(tmp_path))
    importlib.reload(db)
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "t.sqlite")
    db.init()
    con = db.connect()
    root = tmp_path / "lib"
    (root / "! English" / "EDGE").mkdir(parents=True)
    con.execute("DELETE FROM library")
    con.execute("INSERT INTO library (id, name, root) VALUES (1, 'Magazines', ?)", (str(root),))
    con.commit()
    lib = con.execute("SELECT * FROM library WHERE id=1").fetchone()
    return con, scan, lib, root


def test_empty_root_does_not_flag_everything_missing(tmp_path, monkeypatch):
    con, scan, lib, root = _scan_db(tmp_path, monkeypatch)
    monkeypatch.setattr(scan, "MAX_MISSING", 3)
    for n in range(1, 11):
        (root / "! English" / "EDGE" / f"EDGE Issue {n:03d}.cbz").write_bytes(b"x" * n)
    assert scan.scan_library(con, lib)["new"] == 10
    for f in (root / "! English" / "EDGE").iterdir():
        f.unlink()
    stats = scan.scan_library(con, lib)
    assert stats["missing"] == 0 and stats["missing_skipped"] == 10
    assert con.execute("SELECT count(*) FROM item WHERE missing=1").fetchone()[0] == 0


def test_few_deletes_are_flagged_missing(tmp_path, monkeypatch):
    con, scan, lib, root = _scan_db(tmp_path, monkeypatch)
    monkeypatch.setattr(scan, "MAX_MISSING", 3)
    for n in range(1, 11):
        (root / "! English" / "EDGE" / f"EDGE Issue {n:03d}.cbz").write_bytes(b"x" * n)
    scan.scan_library(con, lib)
    (root / "! English" / "EDGE" / "EDGE Issue 001.cbz").unlink()
    assert scan.scan_library(con, lib)["missing"] == 1


def test_move_keeps_live_item_not_a_deleted_copy(tmp_path, monkeypatch):
    con, scan, lib, root = _scan_db(tmp_path, monkeypatch)
    d = root / "! English" / "EDGE"
    for order in ("ab", "ba"):  # whichever of the two rows is older
        first, second = (d / f"EDGE {order} {n}.cbz" for n in order)
        data = order.encode()
        first.write_bytes(data)
        second.write_bytes(data)
        scan.scan_library(con, lib)
        ids = {r["relpath"].rsplit("/", 1)[1]: r["id"] for r in con.execute("SELECT id, relpath FROM item")}
        live, dead = d / f"EDGE {order} a.cbz", d / f"EDGE {order} b.cbz"
        dead.unlink()
        scan.scan_library(con, lib)
        live.rename(d / f"EDGE {order} moved.cbz")
        stats = scan.scan_library(con, lib)
        assert stats["moved"] == 1 and stats["missing"] == 0
        row = con.execute("SELECT id, missing FROM item WHERE relpath LIKE ?", (f"%{order} moved.cbz",)).fetchone()
        assert (row["id"], row["missing"]) == (ids[live.name], 0)


def test_replaced_file_drops_cover_and_text(tmp_path, monkeypatch):
    from magindex import pages
    con, scan, lib, root = _scan_db(tmp_path, monkeypatch)
    monkeypatch.setattr(pages, "CACHE_DIR", tmp_path / "cache")
    names = [root / "! English" / "EDGE" / f"EDGE Issue 00{n}.cbz" for n in (1, 2, 3)]
    for f in names:
        f.write_bytes(f.name.encode())
    scan.scan_library(con, lib)

    def fill():
        for r in con.execute("SELECT id FROM item").fetchall():
            for kind in ("raw", "pdf"):
                (tmp_path / "cache" / kind / str(r["id"])).mkdir(parents=True, exist_ok=True)
            pages.thumb_path(r["id"]).parent.mkdir(exist_ok=True)
            pages.thumb_path(r["id"]).write_bytes(b"old")
            con.execute("DELETE FROM page_text WHERE item_id=?", (r["id"],))
            con.execute("INSERT INTO page_text (item_id, page, text) VALUES (?, 0, 'oldtext')", (r["id"],))
            con.execute("INSERT OR REPLACE INTO item_ocr (item_id, status) VALUES (?, 'done')", (r["id"],))
        con.commit()

    def left():
        found = {r[0] for r in con.execute("SELECT item_id FROM page_text JOIN page_fts ON page_fts.rowid=page_text.id"
                                           " WHERE page_fts MATCH 'oldtext'")}
        assert found == {r[0] for r in con.execute("SELECT item_id FROM item_ocr")}
        assert found == {int(p.stem) for p in (tmp_path / "cache/thumbs").iterdir()}
        assert found == {int(p.name) for k in ("raw", "pdf") for p in (tmp_path / "cache" / k).iterdir()}
        return found
    fill()
    ids = {r["relpath"][-5]: r["id"] for r in con.execute("SELECT id, relpath FROM item")}
    names[0].write_bytes(b"quite another scan of it")
    names[1].touch()
    import os
    os.utime(names[1], (1, 1))                                                    # touched, but the same file
    assert scan.scan_library(con, lib)["updated"] == 2
    assert left() == {ids["2"], ids["3"]}
    names[2].write_bytes(b"and another one")
    assert scan.add_file(con, lib, "! English/EDGE/EDGE Issue 003.cbz") == ids["3"]
    assert left() == {ids["2"]}
