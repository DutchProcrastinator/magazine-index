import time

import pytest

from magindex.sources import archive_org, find, index
from tests.test_meta import con  # noqa: F401  (fixture: EDGE #42 Feb 1997)


def doc(ident, title, **kw):
    return {"identifier": ident, "title": title, **kw}


@pytest.fixture
def ix(con, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setattr(index.db, "DATA_DIR", tmp_path)
    monkeypatch.setattr(index, "PAGE", 2)
    c = index.connect()
    yield c
    c.close()


def site(monkeypatch, docs, lie=0, fail_at=None):
    """A fake archive.org listing, two items per page."""
    calls = []

    def scrape(q, count, cursor):
        n = int(cursor or 0)
        calls.append(n)
        if n == fail_at:
            raise OSError("down")
        res = {"items": docs[n:n + 2], "total": len(docs) - n + lie}
        if n + 2 < len(docs):
            res["cursor"] = str(n + 2)
        return res
    monkeypatch.setattr(index, "_scrape", scrape)
    monkeypatch.setattr(index, "_search", lambda q, rows, page=1: {
        "numFound": len(docs), "docs": docs[(page - 1) * rows:page * rows]})
    return calls


DOCS = [doc("a", "Edge 043 (March 1997)", language="eng", downloads=5), doc("b", "Edge 042", downloads=9),
        doc("c", "Kijk 1985-03", language=["dut"]), doc("d", "Élan 1990", language="eng"),
        doc("e", "Edge Collection", date="1999-01-01T00:00:00Z", language="eng")]


def idents(*a, **kw):
    return [h.offer.ident for h in index.find(*a, **kw)[0]]


def test_full_crawl_and_search(ix, monkeypatch):
    assert index.status() is None
    site(monkeypatch, DOCS)
    index.full(ix)
    assert index.status()["items"] == 5
    assert idents(["edge"]) == ["b", "a", "e"]          # most downloaded first
    assert idents(["edge"], (1997, 1999)) == ["a", "e"]
    assert idents(["edge"], language="Dutch") == ["b"]   # no label: could be Dutch
    assert idents(["kijk"], language="Dutch") == ["c"]
    assert idents(["elan"]) == ["d"]
    assert index.find(["edge"], limit=1)[1] == 3


def test_second_crawl_drops_and_renames(ix, monkeypatch):
    site(monkeypatch, DOCS)
    index.full(ix)
    site(monkeypatch, [doc("a", "Wedge 43")] + DOCS[1:4])
    index.full(ix)
    assert idents(["edge"]) == ["b"] and idents(["wedge"]) == ["a"]


def test_wrong_listing_keeps_index(ix, monkeypatch):
    site(monkeypatch, DOCS)
    index.full(ix)
    site(monkeypatch, [doc("x", "Other")], lie=5000)
    with pytest.raises(index.CrawlError):
        index.full(ix)
    assert index.status()["items"] == 5 and idents(["other"]) == []


def test_interrupted_crawl_resumes(ix, monkeypatch):
    site(monkeypatch, DOCS, fail_at=2)
    with pytest.raises(OSError):
        index.full(ix)
    assert index.status() is None
    calls = site(monkeypatch, DOCS)
    index.full(ix)
    assert calls == [2, 4] and index.status()["items"] == 5


def test_update(ix, monkeypatch):
    site(monkeypatch, DOCS)
    index.full(ix)
    site(monkeypatch, [doc("f", "Edge 044"), doc("b", "Edge 042 (February 1997)")])
    assert index.update(ix) == 2
    assert index.status()["items"] == 6
    monkeypatch.setattr(index, "UPDATE_MAX", 1)
    assert index.update(ix) is None


def test_find_uses_index(con, ix, monkeypatch):  # noqa: F811
    site(monkeypatch, DOCS)
    index.full(ix)
    live = []
    monkeypatch.setattr(find, "_cache", {})
    monkeypatch.setattr(archive_org, "find", lambda w, y=None: live.append(w) or ([], 0))
    r = find.find(con, "edge")
    assert r["index"]["items"] == 5 and not live
    assert {h.offer.ident: st for h, st in r["groups"][0]["rows"]} == {"a": "missing", "b": "have", "e": "unsure"}
    assert find.find(con, "edge", live=True)["index"] is None and len(live) == 1
    assert find.find(con, "kijk", language="any")["index"] is None and len(live) == 2


def test_set_files_are_kept(con, ix, monkeypatch):  # noqa: F811
    site(monkeypatch, DOCS)
    index.full(ix)
    asked = []
    monkeypatch.setattr(archive_org, "files", lambda i: asked.append(i) or [("s/Edge 042.pdf", 5), ("s/Edge 043.pdf", 6)])
    for _ in range(2):
        r = find.list_set(con, "e")
    assert [(o.issue, st) for o, st in r["rows"]] == [("42", "have"), ("43", "missing")] and asked == ["e"]
    ix.execute("UPDATE files SET fetched_at=?", (time.time() - 40 * 86400,))
    ix.commit()
    find.list_set(con, "e")
    assert len(asked) == 2


def test_weekly_check_reuses_file_lists(ix, monkeypatch):
    asked = []
    monkeypatch.setattr(archive_org, "files", lambda i: asked.append(i) or [("Edge 042.pdf", 5), ("Edge 043.pdf", 6)])
    monkeypatch.setattr(archive_org, "_get", lambda url: {"response": {"numFound": 1, "docs": [doc("s", "Edge Collection")]}})
    for _ in range(2):
        assert [o.issue for o in archive_org.search("EDGE", "English")] == ["42", "43"]
    assert asked == ["s"]


def test_collections(ix, monkeypatch):
    index.upsert(ix, [doc("a", "Edge 1", collection=["videogamemagazines", "texts", "magazine_rack", "fav-me"]),
                      doc("b", "Edge 2")], 1)
    assert [r[0] for r in ix.execute("SELECT collections FROM offer ORDER BY ident")] == ["videogamemagazines", None]
    monkeypatch.setattr(archive_org, "_get", lambda url: {"response": {"docs": [
        doc("computermagazines", "Computer Magazines", collection=["magazine_rack"]),
        doc("byte-magazine", "BYTE", collection=["computermagazines", "magazine_rack"])]}})
    assert index.read_collections(ix) == 1
    assert index.get_state(ix, "collections")["names"] == {"byte-magazine": "BYTE"}
