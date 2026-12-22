import pytest

from magindex import download, sources
from magindex.sources import browse, catalog, find, index
from tests.test_catalog import Entry
from tests.test_index import con, doc, ix  # noqa: F401  (fixtures)


@pytest.mark.parametrize("title,name", [
    ("ScientificAmerican1897v076n02", "ScientificAmerican"),
    ("RedEye Chicago Magazine 20110709", "RedEye Chicago Magazine"),
    ("Everybody's Magazine v39 n04", "Everybody's Magazine"),
    ("Weird Tales v30n01 (1937 07)", "Weird Tales"),
    ("Every Bloomin' Thing - V03 N08", "Every Bloomin' Thing"),
    ("1922.09.09 The Weekly Review of the Far East", "The Weekly Review of the Far East"),
    ("197606 Popular Electronics", "Popular Electronics"),
    ("1950 11 November - Pioneer Magazine", "Pioneer Magazine"),
    ("2004 Phoenix Metro Football Magazine", "Phoenix Metro Football Magazine"),
    ("Werkszeitung Hoesch - Neuessen — Ausgabe 03", "Werkszeitung Hoesch - Neuessen"),
    ("Fah Thai - November 2012", "Fah Thai"),
    ("Kirby Sales - January & February 1970", "Kirby Sales"),
    ("BYTE Vol 10-09 1985-09", "BYTE"),
    ("73 Magazine (March 1980)", "73 Magazine"),
    ("Commodore 64 Magazine Issue 3", "Commodore 64 Magazine"),
    ("The Marine Review", "The Marine Review"),
    ("October 1999 Palmetto Partisan Journal", "Palmetto Partisan Journal"),
    ("May 12 2019 Bethel Bulletin", "Bethel Bulletin"),
    ("1984", "1984"),
])
def test_title_name(title, name):
    assert browse.title_name(title) == name


def test_genre_of():
    assert browse.genre_of("videogamemagazinesmisc videogamemagazines") == "Video games"
    assert browse.genre_of("atari-newsletters computernewsletters newsletters") == "Computer clubs & newsletters"
    assert browse.genre_of("newsletters_inbox newsletters") == "Newsletters"
    assert browse.genre_of("magazine_rack_misc") is None and browse.genre_of(None) is None
    assert {s.genre for s in find.SOURCES.values() if hasattr(s, "genre")} <= set(browse.GENRES)


GAME, NEWS = ["videogamemagazines", "magazine_rack", "fav-me"], ["newsletters"]


@pytest.fixture
def listed(ix, monkeypatch):  # noqa: F811
    index.upsert(ix, [
        doc("e1", "Edge 043 (March 1997)", language="eng", collection=GAME, downloads=5),
        doc("e2", "Edge 042", collection=GAME, downloads=9), doc("e3", "Edge Issue 44 1997", collection=NEWS),
        doc("k1", "Kijk 1985-03", language="dut", collection="sciencemagazines"),
        *[doc(f"r{n}", f"The RCM magazine {n}", collection=NEWS) for n in range(48, 54)],
    ], 1)
    index.set_state(ix, updated_at=1.0)
    ix.commit()
    web = catalog.connect()
    e = Entry("a/edge45.pdf", "EDGE", catalog.read("Edge Issue 45 (May 1997)"))
    web.execute("INSERT INTO web_offer (source, ident, name, key, title, issue, year, month, language) VALUES"
                " ('retromags.com', ?, 'EDGE', 'edge', ?, '45', 1997, 5, 'English')", (e.ident, e.title))
    web.commit()
    web.close()
    browse.rebuild()


def test_nameless_issue_is_named_after_its_collection(ix):  # noqa: F811
    index.upsert(ix, [doc("t1", "September 1955, Vol 28, No. 7", collection=["TattersallsClubSydney", "magazine_rack_misc"]),
                      doc("t2", "Volume 57, Number 09 (September 1939)", collection=["etude", "musicmagazines"]),
                      doc("t3", "June 1950", collection=["magazine_rack_misc"])], 1)
    index.set_state(ix, updated_at=1.0, collections={"at": 1, "names": {
        "TattersallsClubSydney": "Tattersall's Club, Sydney", "etude": "The Etude Archive",
        "magazine_rack_misc": "Miscellaneous"}})
    ix.commit()
    browse.rebuild()
    assert {(m["name"], m["genre"]) for m in browse.magazines(BOTH, few=True)[0]} == {
        ("Tattersall's Club, Sydney", "Other"), ("The Etude", "Music & audio"), ("June", "Other")}


BOTH = ["archive.org", "retromags.com"]


def test_genres_and_magazines(listed):
    assert [(g["name"], g["mags"], g["issues"]) for g in browse.genres(BOTH)] == [
        ("Video games", 1, 4), ("Newsletters", 1, 6)]
    assert [g["name"] for g in browse.genres(BOTH, few=True)] == ["Video games", "Science", "Newsletters"]
    assert [g["name"] for g in browse.genres(BOTH, "Dutch", few=True)] == ["Science"]
    rows, total = browse.magazines(BOTH, "Video games")
    assert total == 1 and (rows[0]["n"], rows[0]["y0"], rows[0]["cover"]) == (4, 1997, "e2")
    assert browse.magazines(["archive.org"], "Video games")[0][0]["n"] == 3
    assert not browse.magazines(["retromags.com"])[0]   # one issue there: hidden
    assert browse.magazines(BOTH, q="100%", few=True) == ([], 0)
    for sort in browse.SORTS:
        assert browse.magazines(BOTH, sort=sort, few=True)[1] == 3


def test_magazine_issues(listed, monkeypatch):
    m = browse.magazine(BOTH, "edge")
    assert [h.offer.ident for h in m["hits"]] == ["e3", "e1", "a/edge45.pdf", "e2"]
    assert m["years"] == [(1997, 3), (None, 1)] and m["year"] == "all"
    assert [h.offer.ident for h in browse.magazine(BOTH, "edge", "none")["hits"]] == ["e2"]
    monkeypatch.setattr(browse, "ISSUES", 2)
    m = browse.magazine(BOTH, "edge")
    assert (m["year"], m["shown"], m["pages"], len(m["hits"])) == ("1997", 3, 2, 2)
    assert len(browse.magazine(BOTH, "edge", "1997", 2)["hits"]) == 1
    assert browse.magazine(["retromags.com"], "kijk") is None


def test_switching_off(con, listed):  # noqa: F811
    sid = con.execute("SELECT id FROM series").fetchone()[0]
    sources.store(con, "archive.org", sid, [index.find(["Edge", "043"])[0][0].offer])
    assert sources.compare(con, sid)["missing"]
    sources.switch(con, {"retromags.com"}, list(find.SOURCES))
    assert find.enabled(con) == ["retromags.com"]
    assert not sources.compare(con, sid)["missing"]
    assert download.enqueue(con, sid, [("archive.org", "e1", "")]) == 0
    r = find.find(con, "edge")
    assert [h.source for g in r["groups"] for h, _ in g["rows"]] == ["retromags.com"] and r["index"] is None
    assert find.find(con, "edge", "archive.org")["shown"] == 0
    sources.switch(con, set(find.SOURCES), list(find.SOURCES))
    assert sources.compare(con, sid)["missing"]   # the offers were kept
    assert download.enqueue(con, sid, [("archive.org", "e1", "")]) == 1


def test_pages(con, listed, monkeypatch):  # noqa: F811
    TestClient = pytest.importorskip("fastapi.testclient").TestClient
    monkeypatch.setenv("MAGINDEX_NO_RUNNER", "1")
    from magindex import app
    monkeypatch.setattr(app, "con", lambda: con)
    c = TestClient(app.app)
    assert "Video games" in c.get("/browse").text
    assert "/browse/title/edge" in c.get("/browse?genre=Video+games").text
    page = c.get("/browse/title/edge").text
    assert "Edge 043" in page and "in library" in page
    assert c.get("/browse/title/nothing").status_code == 404
    assert page.count('name="pick"') == 2 and 'value="EDGE"' in page   # #43 and #44; #42 is in the library, #45 not downloadable
    r = c.post("/downloads", data={"pick": '["archive.org","e1",""]', "name": "EDGE", "language": "English"})
    assert r.json()["queued"] == 1 and "download queued" in c.get("/find?q=edge").text
    assert c.post("/downloads", data={"pick": "x", "name": "EDGE", "language": "English"}).status_code == 400
    monkeypatch.setattr(index, "files", lambda i: [("EDGE 044.pdf", 5), ("Edge 045.pdf", 0), ("Panorama 9.pdf", 5)])
    page = c.get("/find/set/e3").text
    assert page.count('name="pick"') == 3 and page.count("data-unsure") == 1 and "#45" in page and 'value="EDGE"' in page
    monkeypatch.setattr(index, "files", lambda i: [])
    assert c.get("/find/set/e3").text.count('name="pick"') == 1   # the PDF that the site makes
    c.post("/settings/sources", data={"on": ["archive.org"]})
    assert "retromags.com" not in c.get("/browse/title/edge").text
    c.post("/settings/sources", data={})
    assert "switched off" in c.get("/browse").text and "switched off" in c.get("/find").text
    assert c.get("/find/set/e1", follow_redirects=False).status_code == 303
    assert c.get("/settings").text.count('name="on"') == len(find.SOURCES)
