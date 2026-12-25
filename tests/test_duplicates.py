import io
import random
import zipfile

import pytest

from magindex import duplicates, meta
from tests.test_meta import con  # noqa: F401


def picture(seed, size=(400, 560), quality=90):
    from PIL import Image
    rnd = random.Random(seed)
    img = Image.frombytes("L", (6, 8), bytes(rnd.randrange(256) for _ in range(48))).resize(size, Image.BICUBIC)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=quality)
    return buf.getvalue()


@pytest.fixture
def scans(con, tmp_path):  # noqa: F811
    """EDGE #42 twice: scan 1 has pages 0-9, the smaller scan lacks 4 and 5 and has an extra last page."""
    con.execute("UPDATE library SET root=? WHERE id=1", (str(tmp_path),))
    folder = tmp_path / "! English" / "EDGE"
    folder.mkdir(parents=True)
    sid = con.execute("SELECT series_id FROM item WHERE id=1").fetchone()[0]
    first, second = "EDGE Issue 042 (February 1997).cbz", "EDGE 042.cbz"
    for name, seeds, kw in ((first, range(10), {}), (second, [0, 1, 2, 3, 6, 7, 8, 9, 50], {"size": (200, 285), "quality": 60})):
        with zipfile.ZipFile(folder / name, "w") as z:
            for n, s in enumerate(seeds):
                z.writestr(f"p{n:03d}.jpg", picture(s, **kw))
    con.execute("INSERT INTO item (id, library_id, series_id, relpath, title, size, mtime, phash)"
                " VALUES (3,1,?,?,?,1,1,'y')", (sid, f"! English/EDGE/{second}", "EDGE 042"))
    meta.apply(con, 3)
    con.commit()
    return con


def test_groups_need_matching_dates(scans):
    assert [[i["id"] for i in g] for g in duplicates.groups(scans)] == [[1, 3]]    # no date fits any date
    meta.set_fields(scans, 3, {"year": 1999})
    assert not duplicates.groups(scans)
    meta.set_fields(scans, 3, {"year": 1997, "kind": "special"})
    assert not duplicates.groups(scans)


def test_compare_finds_missing_pages(scans):
    g = duplicates.groups(scans)[0]
    assert duplicates.compare(scans, g) == {}                                      # not read yet
    for it in duplicates.todo(scans):
        duplicates.read_pages(scans, it)
    info = duplicates.compare(scans, duplicates.groups(scans)[0])
    assert info[1]["only"] == [4, 5] and info[3]["only"] == [8]
    assert (info[1]["width"], info[3]["height"]) == (400, 285)
    assert not duplicates.todo(scans)
    scans.execute("UPDATE item SET phash='new' WHERE id=3")                        # file replaced
    assert [i["id"] for i in duplicates.todo(scans)] == [3]


def test_unmatched_ignores_equal_gaps():
    assert duplicates.unmatched([(0, 0), (3, 3)], 5, 4) == ([4], [])
    assert duplicates.unmatched([], 2, 2) == ([], [])


def test_choices(scans):
    with pytest.raises(ValueError):
        duplicates.choose(scans, [1, 3], [])
    duplicates.choose(scans, [1, 3], [1])
    assert [(r["id"], len(r["keep"])) for r in duplicates.to_remove(scans)] == [(3, 1)]
    scans.execute("UPDATE item SET missing=1 WHERE id=1")                          # the kept copy is gone
    assert not duplicates.to_remove(scans)
    scans.execute("UPDATE item SET missing=0")
    duplicates.choose(scans, [1, 3], [1, 3])
    assert not duplicates.to_remove(scans)


def test_page(scans, monkeypatch):
    TestClient = pytest.importorskip("fastapi.testclient").TestClient
    monkeypatch.setenv("MAGINDEX_NO_RUNNER", "1")
    from magindex import app
    monkeypatch.setattr(app, "con", lambda: scans)
    c = TestClient(app.app)
    assert "Compare the pages of 2 scans" in c.get("/duplicates").text
    for it in duplicates.todo(scans):
        duplicates.read_pages(scans, it)
    page = c.get("/duplicates").text
    assert "1 to decide" in page and f'/read/1#p=5">5</a>' in page
    assert c.post("/duplicates/choose", data={"id": ["1", "3"], "keep": "1"}).status_code == 200
    assert [r["id"] for r in c.get("/api/duplicates/remove").json()] == [3]
    assert "Nothing to decide" in c.get("/duplicates").text
    c.post("/duplicates/choose", data={"id": ["1", "3"], "undo": "1"})
    assert c.get("/api/duplicates/remove").json() == []
    assert c.post("/duplicates/choose", data={"id": ["1", "3"]}).status_code == 400
    assert c.get("/gaps").status_code == 200


def test_pdf_pages_are_handed_over_without_the_lock(tmp_path, monkeypatch):
    pdfium = pytest.importorskip("pypdfium2")
    from magindex import pages
    doc = pdfium.PdfDocument.new()
    for _ in range(12):
        doc.new_page(200, 300)
    path = str(tmp_path / "a.pdf")
    doc.save(path)
    doc.close()
    seen = []
    for i, img, _ in duplicates._pdf_pages(path):
        assert not pages._pdf_lock.locked()
        seen.append(i)
    assert seen == list(range(12))
