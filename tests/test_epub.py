import json
import zipfile

import pytest

from magindex import epub, ocr, pages, reading, scan
from tests.test_duplicates import picture
from tests.test_meta import con  # noqa: F401

OPF = """<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf"><metadata>
<meta name="cover" content="logo"/></metadata><manifest>
<item id="logo" href="img/logo.jpg" media-type="image/jpeg"/><item id="c1" href="text/One%20a.xhtml"/>
<item id="c2" href="text/two.html"/><item id="gone" href="text/gone.html"/>
<item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/></manifest>
<spine toc="ncx"><itemref idref="c1"/><itemref idref="gone"/><itemref idref="c2"/></spine></package>"""
NCX = """<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/"><navMap>
<navPoint><navLabel><text>One</text></navLabel><content src="text/One%20a.xhtml"/>
<navPoint><navLabel><text> Part
 b</text></navLabel><content src="text/one a.xhtml#b"/></navPoint></navPoint>
<navPoint><navLabel><text>Nowhere</text></navLabel><content src="text/gone.html"/></navPoint></navMap></ncx>"""
ONE = """<?xml version="1.0" encoding="utf-8"?><!DOCTYPE html><html xmlns="http://www.w3.org/1999/xhtml"><head><title/>
<style>p { color: red }</style></head><body><p><img src="../img/cover.jpg"/>Caf&eacute;&nbsp;society
goes on.</p><p id="b">Zork</p></body></html>"""


@pytest.fixture
def book(tmp_path):
    p = tmp_path / "Game Books" / "Zork (1983).epub"
    p.parent.mkdir()
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("mimetype", "application/epub+zip")
        z.writestr("META-INF/container.xml", '<container><rootfiles><rootfile full-path="OEBPS/a.opf"/></rootfiles></container>')
        z.writestr("OEBPS/a.opf", OPF)
        z.writestr("OEBPS/toc.ncx", NCX)
        z.writestr("OEBPS/Text/One a.xhtml", ONE)     # links say "text/"
        z.writestr("OEBPS/text/two.html", "<html><body><p>Broken <br>markup &amp; more</body></html>")
        z.writestr("OEBPS/img/logo.jpg", picture(1, (300, 40)))
        z.writestr("OEBPS/img/cover.jpg", picture(2, (400, 600)))
    return p


def test_book(book):
    with epub.Book(str(book)) as b:
        assert b.chapters() == ["OEBPS/Text/One a.xhtml", "OEBPS/text/two.html"]
        assert [(t["label"], t["chapter"], t["frag"], t["level"]) for t in b.toc()] == [("One", 0, "", 0), ("Part b", 0, "b", 1)]
        assert b.cover() == picture(2, (400, 600))    # the declared cover is a logo
        data, mime = b.file("OEBPS/text/one a.xhtml")
        assert mime.startswith("application/xhtml+xml") and "Caf&#233;&#160;society" in data.decode()
        assert b.file("OEBPS/text/two.html")[1].startswith("text/html")
        assert b.text("OEBPS/Text/One a.xhtml") == "Café society goes on.\n\nZork"
        with pytest.raises(KeyError):
            b.file("../secret")


def test_not_an_epub(tmp_path):
    with zipfile.ZipFile(tmp_path / "x.epub", "w") as z:
        z.writestr("a.txt", "x")
    with pytest.raises(ValueError):
        epub.Book(str(tmp_path / "x.epub"))


def test_in_the_app(book, con, tmp_path, monkeypatch):  # noqa: F811
    TestClient = pytest.importorskip("fastapi.testclient").TestClient
    monkeypatch.setenv("MAGINDEX_NO_RUNNER", "1")
    from magindex import app
    monkeypatch.setattr(app, "con", lambda: con)
    monkeypatch.setattr(pages, "CACHE_DIR", tmp_path / "cache")
    con.execute("UPDATE library SET root=? WHERE name='Guides'", (str(tmp_path),))
    lib = con.execute("SELECT * FROM library WHERE name='Guides'").fetchone()
    con.commit()
    assert scan.scan_library(con, lib)["new"] == 1
    i = con.execute("SELECT id FROM item WHERE relpath LIKE '%.epub'").fetchone()[0]
    c = TestClient(app.app)
    page = c.get(f"/read/{i}").text
    assert "epub.js" in page and "Part b" in page
    r = c.get(f"/epub/{i}/OEBPS/Text/One%20a.xhtml")
    assert r.status_code == 200 and "default-src 'none'" in r.headers["content-security-policy"]
    assert c.get(f"/epub/{i}/nope").status_code == 404 and c.get(f"/page/{i}/0").status_code == 404
    assert c.get(f"/cover/{i}").headers["content-type"] == "image/webp"
    assert "Chapters" in c.get(f"/item/{i}").text
    feed = c.get("/opds/search?q=zork").text
    assert "application/epub+zip" in feed and "opds-pse/stream" not in feed
    # Halfway the last of two chapters is 75%, not finished; at its end it is.
    reading.save(con, i, 1, 2, 0.5)
    assert "width:75%" in c.get("/reading").text
    reading.save(con, i, 1, 2, 1)
    assert [r["id"] for r in reading.shelf(con, "done")] == [i]
    # "Index the text" fills the full-text search without OCR.
    con.commit()
    assert ocr.run(i)["pages"] == 2
    assert [(h["item_id"], h["page"]) for h in ocr.search(con, "zork")] == [(i, 0)]
    assert json.loads(con.execute("SELECT pages FROM item WHERE id=?", (i,)).fetchone()[0])[0].endswith("One a.xhtml")
