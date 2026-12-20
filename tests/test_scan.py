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
