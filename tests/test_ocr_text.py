import gzip
import hashlib
import io
import json
import subprocess

import pytest

from magindex import db, download, ocr
from magindex.sources import archive_org, ocr_text

DATA = b"%PDF the very same scan"
WORDS = [" ".join(f"word{chr(97 + p)}{chr(97 + i % 26)}{chr(97 + i // 26)}" for i in range(100)) for p in range(4)]


@pytest.fixture
def lib(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "data" / "t.sqlite")
    monkeypatch.setattr(download, "QUIET", "")
    db.init()
    con = db.connect()
    con.execute("UPDATE library SET root=? WHERE id=1", (str(tmp_path),))
    con.execute("INSERT INTO series (id, library_id, name, language) VALUES (1, 1, 'EDGE', 'English')")
    (tmp_path / "a.pdf").write_bytes(DATA)
    con.execute("INSERT INTO item (id, library_id, series_id, relpath, title, issue, size, mtime, phash, format,"
                " page_count) VALUES (1, 1, 1, 'a.pdf', 'EDGE 6', '6', ?, 0, 'x', 'pdf', 4)", (len(DATA),))
    con.execute("INSERT INTO source_item (source, series_id, ident, file, title, url, size)"
                " VALUES ('archive.org', 1, 'edge', 'E 6.pdf', 'E 6', 'u', ?)", (len(DATA),))
    con.commit()
    return con


@pytest.fixture
def site(monkeypatch):
    """archive.org with one item; change .files and .data to taste."""
    class Site:
        looked = 0
        text = "".join(WORDS)
        files = [
            {"name": "E 6.pdf", "source": "original", "size": str(len(DATA)), "md5": hashlib.md5(DATA).hexdigest()},
            {"name": "E 6_jp2.zip", "source": "derivative", "original": "E 6.pdf"},
            {"name": "E 6_chocr.html.gz", "source": "derivative", "original": "E 6_jp2.zip"},
            {"name": "E 6_hocr_searchtext.txt.gz", "source": "derivative", "original": "E 6_chocr.html.gz"},
            {"name": "E 6_hocr_pageindex.json.gz", "source": "derivative", "original": "E 6_chocr.html.gz"}]
    s, index, at = Site(), [], 0
    for w in WORDS:
        index.append([at, at + len(w), 0, 0])
        at += len(w)
    s.data = {"E 6_hocr_searchtext.txt.gz": gzip.compress(s.text.encode()),
              "E 6_hocr_pageindex.json.gz": gzip.compress(json.dumps(index).encode())}

    def get(url, **_):
        s.looked += 1
        return {"result": s.files}
    monkeypatch.setattr(archive_org, "_get", get)
    monkeypatch.setattr(archive_org, "open_file", lambda ident, file, **_: io.BytesIO(s.data[file]))
    monkeypatch.setattr(ocr, "ocr_page", lambda item, path, n, lang: WORDS[n])
    return s


def test_imports_identical_file_once(lib, site):
    assert ocr_text.run(lib) == {"imported": 1}
    assert [r["text"] for r in lib.execute("SELECT text FROM page_text ORDER BY page")] == WORDS
    st = ocr.status(lib, 1)
    assert (st["status"], st["pages_done"], st["source"]) == ("done", 4, "archive.org/edge/E 6.pdf")
    assert [r["page"] for r in ocr.search(lib, "wordbaa")] == [1]
    assert ocr_text.run(lib) == {} and site.looked == 1


def test_dry_run_stores_nothing(lib, site):
    assert ocr_text.run(lib, dry=True) == {"same size": 1}
    assert not lib.execute("SELECT 1 FROM page_text UNION ALL SELECT 1 FROM ocr_lookup").fetchone()


@pytest.mark.parametrize("why", ["md5", "pages", "order", "no text"])
def test_refuses_what_does_not_fit(lib, site, monkeypatch, why):
    if why == "md5":
        site.files[0] = dict(site.files[0], md5="0" * 32)
    elif why == "pages":
        lib.execute("UPDATE item SET page_count=5")
        lib.commit()
    elif why == "order":
        monkeypatch.setattr(ocr, "ocr_page", lambda item, path, n, lang: WORDS[n - 1])
    else:
        site.files = site.files[:3]
    assert ocr_text.run(lib) == {"not usable": 1}
    assert not lib.execute("SELECT 1 FROM page_text").fetchone()
    assert ocr_text.run(lib) == {} and site.looked == 1   # remembered


def test_failure_is_tried_again(lib, site):
    data, site.data = site.data, {}
    assert ocr_text.run(lib) == {"failed": 1}
    site.data = data
    assert ocr_text.run(lib) == {"imported": 1}


def test_issue_added_later_is_looked_up_again(lib, site):
    site.files[0] = dict(site.files[0], md5="0" * 32)
    assert ocr_text.run(lib) == {"not usable": 1}
    lib.execute("UPDATE ocr_lookup SET checked_at=datetime('now', '-7 days')")
    lib.execute("UPDATE item SET added_at=datetime('now', '-8 days')")
    lib.commit()
    assert ocr_text.run(lib) == {} and site.looked == 1
    lib.execute("UPDATE item SET added_at=datetime('now', '-1 day')")
    lib.commit()
    assert ocr_text.run(lib) == {"not usable": 1} and site.looked == 2
    assert ocr_text.run(lib) == {} and site.looked == 2


def test_page_that_hangs_is_not_tried_every_week(lib, site, monkeypatch):
    def hang(*_):
        raise subprocess.TimeoutExpired("tesseract", 300)
    monkeypatch.setattr(ocr, "ocr_page", hang)
    assert ocr_text.run(lib) == {"not usable": 1}
    assert ocr_text.run(lib) == {} and site.looked == 1


def test_switched_off_is_no_failure(lib, site, monkeypatch, capsys):
    monkeypatch.setattr(ocr_text, "switched_off", lambda con: {archive_org.NAME})
    monkeypatch.setattr("sys.argv", ["ocr_text"])
    ocr_text.main()
    assert "switched off" in capsys.readouterr().out and not site.looked


def test_leaves_existing_text_alone(lib, site):
    lib.execute("INSERT INTO page_text (item_id, page, text) VALUES (1, 0, 'ours')")
    lib.commit()
    assert ocr_text.run(lib) == {}
    assert not ocr_text.store(lib, {"id": 1}, "eng", WORDS, "x")
    assert [r[0] for r in lib.execute("SELECT text FROM page_text")] == ["ours"]


def test_text_belongs_to_the_file_it_was_made_from():
    files = {f["name"]: f for f in [
        {"name": "a.pdf", "source": "original"}, {"name": "a.cbz", "source": "original"},
        {"name": "a_djvu.xml", "source": "derivative", "original": "a.cbz"}]}
    assert ocr_text.text_files("a.cbz", files) == {"_djvu.xml": "a_djvu.xml"}
    assert ocr_text.text_files("a.pdf", files) == {}


def test_djvu_xml_keeps_empty_pages(site):
    page = "<OBJECT><HIDDENTEXT><PARAGRAPH><LINE><WORD>eer-</WORD></LINE><LINE><WORD>der</WORD><WORD>voor-</WORD>" \
           "<WORD>en</WORD></LINE></PARAGRAPH></HIDDENTEXT></OBJECT>"
    site.data["x_djvu.xml"] = f"<DjVuXML><BODY>{page}<OBJECT/>{page}</BODY></DjVuXML>".encode()
    assert ocr_text.fetch("i", {"_djvu.xml": "x_djvu.xml"}) == ["eerder\nvoor- en", "", "eerder\nvoor- en"]


def test_right_after_a_download(lib, site, monkeypatch, capsys):
    """Also for a magazine that has no stored offers yet."""
    lib.execute("DELETE FROM source_item")
    lib.commit()
    row, remote = {"id": 7, "source": "archive.org", "ident": "edge"}, {"name": "E 6.pdf", "md5": site.files[0]["md5"]}
    data, site.data = site.data, {}
    download.take_text(lib, row, 1, remote)   # a failure is only logged
    assert "no text from" in capsys.readouterr().out
    site.data = data
    download.take_text(lib, dict(row, source="Bitsavers"), 1, remote)
    monkeypatch.setattr(download, "quiet_until", lambda: "06:00")
    download.take_text(lib, row, 1, remote)
    assert site.looked == 1 and not lib.execute("SELECT 1 FROM page_text").fetchone()
    monkeypatch.setattr(download, "quiet_until", lambda: None)
    download.take_text(lib, row, 1, remote)
    assert [r["text"] for r in lib.execute("SELECT text FROM page_text ORDER BY page")] == WORDS
    download.take_text(lib, row, 1, remote)
    assert "has text by now" in capsys.readouterr().out and site.looked == 2
