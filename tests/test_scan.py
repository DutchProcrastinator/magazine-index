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
