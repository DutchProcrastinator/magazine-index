from types import SimpleNamespace

import pytest

from magindex import sources
from magindex.sources import archive_org, title_rest
from tests.test_meta import con  # noqa: F401  (fixture: EDGE #42 Feb 1997, plus PU #161)


@pytest.mark.parametrize("title,name,ok", [
    ("Edge Issue 31 ( April 1996)", "EDGE", True),
    ("The Edge Magazine 12", "EDGE", True),
    ("PC Zone - Issue 001 (1993-04)(Dennis Publishing)(GB)", "PC Zone", True),
    ("Power Unlimited - Jaargang 7 (1999)", "Power Unlimited", True),
    ("Edge Magazine (Australia Edition) Issue 05", "EDGE", False),
    ("Metal Edge Magazine May 1995", "EDGE", False),
    ("Play Meter 1975-01", "PLAY", False),
    ("Edgeworth Issue 3", "EDGE", False),
    ("Amiga Format Issue #21 CDROM Disc (Apr 1991)", "Amiga Format", False),
    ("CD-ROM Today Issue 3", "CD-ROM Today", True),
    ("COMPUTE!'s Gazette Issue 3", "COMPUTE!", False),
    ("Edge '97 Issue 3", "EDGE", True),
])
def test_title_match(title, name, ok):
    assert (title_rest(title, name) is not None) == ok


def test_underscore_date():
    assert sources.parse_offer("Amiga Format", "Amiga Format Issue 001 1989_08 Future".replace("_", " "))[:4] == ("1", None, 1989, 8)


def doc(ident, title, **kw):
    return {"identifier": ident, "title": title, **kw}


def test_bundle_lists_files():
    files = lambda i: [("070.pdf", 5), ("071.pdf", 6)]
    out = archive_org.offers_from(doc("x", "Power Unlimited - Jaargang 7 (1999)"), "Power Unlimited", files)
    assert [(o.issue, o.year, o.file) for o in out] == [("70", 1999, "070.pdf"), ("71", 1999, "071.pdf")]


def test_language():
    assert archive_org.wrong_language({"language": "German"}, "English")
    assert not archive_org.wrong_language({"language": ["eng"]}, "English")
    assert not archive_org.wrong_language({}, "Dutch")


def test_compare(con):  # noqa: F811
    con.execute("DELETE FROM item WHERE id=2")
    titles = ["Edge 042", "Edge February 1997", "Edge Issue 43 (March 1997)", "Edge 043", "Edge 42 (May 2010)",
              "Edge Magazine Archive"]
    offers = [o for n, t in enumerate(titles) for o in archive_org.offers_from(doc(str(n), t), "EDGE", lambda i: [])]
    sources.store(con, "archive.org", 1, offers)
    c = sources.compare(con, 1)
    assert [(label, len(o)) for label, o in c["missing"]] == [("#43 · March 1997", 2)]
    assert [o["title"] for o in c["unsure"]] == ["Edge 42 (May 2010)", "Edge Magazine Archive"]


def test_region_siblings(con):  # noqa: F811
    us, uk = (con.execute("INSERT INTO series (library_id, name, language) VALUES (1, ?, 'English')", (n,)).lastrowid
              for n in ("PC Gamer USA", "PC Gamer UK"))
    offers = [o for n, t in enumerate(["PC Gamer Issue 5 (US)", "PC Gamer Issue 6 (UK)", "PC Gamer Issue 7"])
              for o in archive_org.offers_from(doc(str(n), t), "PC Gamer")]
    sources.store(con, "archive.org", us, offers)
    c = sources.compare(con, us)
    assert [label for label, _ in c["missing"]] == ["#5"]
    assert [o["title"] for o in c["unsure"]] == ["PC Gamer Issue 7"]


def test_status_of_weeklies_and_yearly_numbers():
    def row(title, issue=None, volume=None, year=None, month=None):
        return dict(title=title, issue=issue, volume=volume, year=year, month=month, region=None)

    def status(offer, *items):
        return sources._status(offer, items, None, False)
    jan4, jan11 = (row(f"Radio Week (January {d}, 1930)", year=1930, month=1) for d in (4, 11))
    assert (status(jan11, jan4), status(jan4, jan4)) == ("missing", "have")
    assert status(row("Radio Week January 1930", year=1930, month=1), jan4) == "have"
    n1, n2 = row("x", "2101", None, 1984, 5), row("y", "2102", None, 1984, 5)
    assert (status(n2, n1), status(row("z", "5", None, 1984, 5), n1)) == ("missing", "have")
    assert status(row("Kijk 2010 9", "9", None, 2010), row("k", "9", None, 2009)) == "unsure"
    assert status(row("Edge 90", "90", None, 2001), row("e", "90", None, 2000)) == "have"
    undated, late = row("e", "9"), row("Edge 9", "9", None, 2010)       # may be another run of numbers
    assert (status(late, undated), status(row("Edge 9", "9"), undated)) == ("unsure", "have")
    assert status(late, undated, row("e", "9", None, 2010)) == "have"
    assert sources._status(late, [undated], None, False, undated="have") == "have"


# ---------- search on request ----------

class FakeSite:
    def __init__(self, name, offers):
        self.NAME, self.offers, self.asked = name, offers, []

    def search(self, name, language):
        self.asked.append(name)
        if isinstance(self.offers, Exception):
            raise self.offers
        return self.offers(name)


def edge(*titles):
    return lambda name: [o for n, t in enumerate(titles) for o in archive_org.offers_from(doc(str(n), t), name, lambda i: [])]


@pytest.fixture
def gap(con, monkeypatch):  # noqa: F811
    """run(site, ...) searches with these sites in the test's own thread and returns the final state."""
    from magindex.sources import find, gapsearch

    class Now:
        def __init__(self, target, daemon):
            self.start = target

    class Shared:   # the search closes its connection
        def __getattr__(self, k):
            return (lambda: None) if k == "close" else getattr(con, k)
    monkeypatch.setattr(gapsearch, "_lock", gapsearch.threading.RLock())
    monkeypatch.setattr(gapsearch, "threading", SimpleNamespace(Thread=Now))   # not in the real module: others use it
    monkeypatch.setattr(gapsearch.db, "connect", lambda: Shared())

    def run(*sites, **kw):
        monkeypatch.setattr(find, "SOURCES", {s.NAME: s for s in sites})
        # start() holds the lock while it starts the thread; the RLock lets the same thread in.
        gapsearch.start(con, **kw)
        return gapsearch.status()
    return run


def test_gap_search(con, gap):  # noqa: F811
    small, live = FakeSite("small", edge("Edge Issue 44")), FakeSite("archive.org", edge("Edge 42", "Edge Issue 43"))
    s = gap(live, small, library_id=1)
    assert not s["running"] and s["done"] == s["total"] == len(sources.library_series(con)) and not s["errors"]
    edge_id = con.execute("SELECT id FROM series WHERE name='EDGE'").fetchone()[0]
    assert s["counts"][edge_id] == 2 and {"id": edge_id, "name": "EDGE", "count": 2} in s["new"]
    # Again: the same issues are no longer new, also when a label gets a date.
    live.offers = edge("Edge 42", "Edge Issue 43 (March 1997)", "Edge Issue 45")
    s = gap(live, small, series_id=edge_id)
    assert s["total"] == 1 and s["new"] == [{"id": edge_id, "name": "EDGE", "count": 1}] and s["counts"] == {edge_id: 3}


def test_gap_search_failing_site(con, gap):  # noqa: F811
    from magindex.sources import gapsearch
    for n in range(4):
        i = con.execute("INSERT INTO series (library_id, name, language) VALUES (1, ?, 'English')", (f"Mag{n}",)).lastrowid
        con.execute("INSERT INTO item (library_id, series_id, relpath, title, size, mtime, phash)"
                    " VALUES (1, ?, ?, 'x', 1, 1, 'x')", (i, f"m{n}.pdf"))
    con.execute("INSERT INTO source_off (source) VALUES ('off')")
    con.commit()
    down, off = FakeSite("archive.org", OSError("no answer")), FakeSite("off", edge("Edge 50"))
    sources.store(con, "archive.org", 1, edge("Edge Issue 43")("EDGE"))
    s = gap(down, off, FakeSite("small", edge()), library_id=1)
    assert len(down.asked) == len(s["errors"]) == gapsearch.MAX_FAILURES and not off.asked
    assert s["done"] == s["total"] and s["counts"][1] == 1   # what was found before stays


def test_hurry(monkeypatch):
    tried = []

    def fetch(url, timeout):
        tried.append(timeout)
        raise TimeoutError
    monkeypatch.setattr(archive_org, "_fetch", fetch)
    monkeypatch.setattr(archive_org.time, "sleep", lambda s: None)
    with pytest.raises(TimeoutError), archive_org.hurry():
        archive_org._get("x")
    with pytest.raises(TimeoutError):
        archive_org._get("x")
    assert tried == [30, 30, 60, 60, 60, 60]


def test_changed_set_is_listed_again(tmp_path, monkeypatch):
    from magindex.sources import index
    monkeypatch.setattr(index.db, "DATA_DIR", tmp_path)
    listed = iter([[("1.pdf", 1)], [("1.pdf", 1), ("2.pdf", 1)]])
    monkeypatch.setattr(archive_org, "files", lambda i: next(listed))
    old = archive_org.changed_at({"oai_updatedate": ["2013-03-21T23:49:32Z", "2025-01-02T03:22:17Z"]})
    assert 1.7e9 < old < 1.75e9 and archive_org.changed_at({}) == 0
    assert len(index.files("x", old)) == len(index.files("x", old)) == 1
    import time
    assert len(index.files("x", time.time() + 5)) == 2


def test_gap_search_pages(con, gap, monkeypatch):  # noqa: F811
    TestClient = pytest.importorskip("fastapi.testclient").TestClient
    monkeypatch.setenv("MAGINDEX_NO_RUNNER", "1")
    from magindex import app
    monkeypatch.setattr(app, "con", lambda: con)
    gap(FakeSite("archive.org", edge("Edge Issue 43")), series_id=1)
    c = TestClient(app.app)
    page = c.get("/gaps").text
    assert "Search for missing issues" in page and 'data-available="1">1</a>' in page
    assert "Search again now" in c.get("/available/1").text and c.get("/series/1").status_code == 200
    assert c.post("/gaps/search", data={"series": "1"}, headers={"origin": "http://elsewhere.example"}).status_code == 403
    assert c.post("/gaps/search", data={"series": "1"}).status_code == 200
    assert c.get("/api/gaps/search").json()["done"] == 1
    assert c.post("/gaps/search/stop").status_code == 200


def test_download_all_found(con, gap, monkeypatch):  # noqa: F811
    TestClient = pytest.importorskip("fastapi.testclient").TestClient
    monkeypatch.setenv("MAGINDEX_NO_RUNNER", "1")
    from magindex import app, download
    monkeypatch.setattr(app, "con", lambda: con)
    c = TestClient(app.app, follow_redirects=False)
    queued = lambda: [r[0] for r in con.execute("SELECT title FROM download WHERE status='queued' ORDER BY id")]
    look_only = FakeSite("look", edge("Edge Issue 60"))
    look_only.downloads = False
    site = FakeSite("archive.org", edge("Edge Issue 43"))
    gap(site, series_id=1)
    site.offers = edge("Edge Issue 43", "Edge Issue 44", "Edge Issue 45")
    gap(site, look_only, series_id=1)
    # New are 44, 45 and 60; 60 can't be downloaded here.
    assert c.get("/api/gaps/search").json()["found"]["count"] == c.get("/api/gaps/search?series=1").json()["found"]["count"] == 2
    assert "Download all available (3)" in c.get("/gaps").text
    assert "Download missing (3)" in c.get("/series/1", follow_redirects=True).text
    assert c.post("/gaps/download", data={"what": "new"}, headers={"origin": "http://elsewhere.example"}).status_code == 403
    assert c.post("/gaps/download", data={"what": "all"}).status_code == 400
    assert c.post("/gaps/download", data={"what": "new", "series": "1"}).headers["location"].startswith("/jobs")
    assert queued() == ["Edge Issue 44", "Edge Issue 45"]
    assert c.get("/api/gaps/search").json()["found"]["count"] == 0
    c.post("/gaps/download", data={"what": "all", "series": "999"})
    assert len(queued()) == 2
    c.post("/gaps/download", data={"what": "all", "series": "1"})
    c.post("/gaps/download", data={"what": "all", "lib": "1"})
    assert queued() == ["Edge Issue 44", "Edge Issue 45", "Edge Issue 43"]
    assert "Cancel all queued" in c.get("/jobs").text and "Download all available" not in c.get("/gaps").text
    assert "Download missing" not in c.get("/series/1", follow_redirects=True).text
    con.execute("UPDATE download SET status='running' WHERE title='Edge Issue 44'")
    c.post("/downloads/cancel-queued")
    assert not queued() and download.overview(con)["running"]


def test_download_all_skips_what_was_deleted(con):  # noqa: F811
    from magindex import download
    sources.store(con, "archive.org", 1, edge("Edge Issue 43", "Edge Issue 44", "Edge Issue 45")("EDGE"))
    take = lambda: [o["title"] for o in download.takeable(con, 1)]
    i = con.execute("INSERT INTO item (library_id, series_id, relpath, title, issue, size, mtime, phash, missing)"
                    " VALUES (1, 1, 'x43.pdf', 'EDGE 43', '43', 1, 1, 'x', 1)").lastrowid
    assert len(take()) == 3     # only gone from the disk
    con.execute("INSERT INTO deletion (item_id, library_id, relpath, size, status) VALUES (?, 1, 'x43.pdf', 1, 'trashed')", (i,))
    assert take() == ["Edge Issue 44", "Edge Issue 45"]
    download.enqueue(con, 1, [("archive.org", o["ident"], o["file"]) for o in download.takeable(con, 1)][:1])
    con.execute("UPDATE download SET status='done'")
    assert take() == ["Edge Issue 45"]


def missing(con, series_id, *titles, **kw):
    name = sources.base_name(con.execute("SELECT name FROM series WHERE id=?", (series_id,)).fetchone()[0])[0]
    offers = [o for n, t in enumerate(titles) for o in archive_org.offers_from(doc(kw.get("ident", "x") + str(n), t), name, lambda i: [])]
    sources.store(con, "archive.org", series_id, offers)
    c = sources.compare(con, series_id)
    return [label for label, _ in c["missing"]], [o["title"] for o in c["unsure"]]


def add_series(con, name, **meta):
    i = con.execute("INSERT INTO series (library_id, name, language) VALUES (1, ?, 'English')", (name,)).lastrowid
    for k, v in meta.items():
        con.execute(f"UPDATE series SET {k}=? WHERE id=?", (v, i))
    return i


def test_namesakes(con):  # noqa: F811
    s = add_series(con, "Analog", run="1981 – 1989", not_names="Something, Other-One")
    assert missing(con, s, "Analog (May 1985)", "Analog (May 1965)", "Analog (June 1985)(X)(DE)") == (
        ["May 1985"], ["Analog (May 1965)", "Analog (June 1985)(X)(DE)"])
    assert missing(con, s, "Analog (May 1985)", ident="other-one")[0] == []


def test_run_years():
    assert sources.run_years(None, [1990]) is None
    assert sources.run_years("July 1993 –", [1995]) == (1993, 9999)
    assert sources.run_years("1990 – 1995", []) == (1990, 1995)
    assert sources.run_years("October 1992 –", [1988, 1998]) == (1988, 9999)


def test_offers_of_a_sibling(con):  # noqa: F811
    play, _uk = add_series(con, "PLAY"), add_series(con, "Play (UK)")
    assert missing(con, play, "Play Issue 45 (2005-09)(X)(US)", "Play Issue 191 (2010-05)(X)(GB)") == (["#45 · September 2005"], [])
    compute, _gazette = add_series(con, "COMPUTE!"), add_series(con, "Compute!'s Gazette")
    sources.store(con, "archive.org", compute, [
        sources.Offer("set", f, f, "u", 1, n, None, 1983, 9, None) for f, n in (("Compute! Issue 40.pdf", "40"), ("COMPUTE!'s Gazette 3.pdf", "3"))])
    c = sources.compare(con, compute)
    assert [label for label, _ in c["missing"]] == ["#40 · September 1983"] and not c["unsure"]


def test_two_numberings_are_one_issue(con):  # noqa: F811
    s = add_series(con, "Video Games")
    assert len(missing(con, s, "Video Games Vol. 2 No. 1 (October 1983)", "Video Games Issue 13 Vol. 2 (October 1983)", "Video Games (October 1983)")[0]) == 1
    assert len(missing(con, s, "Video Games Vol. 1 No. 12 (October 1983)", "Video Games Vol. 2 No. 1 (October 1983)")[0]) == 2
    assert len(missing(con, s, "Video Games Vol. 9 No. 23 (October 1983)", "Video Games Vol. 9 No. 24 (October 1983)")[0]) == 2
    u = add_series(con, "Atari User")
    con.execute("INSERT INTO item (library_id, series_id, relpath, title, issue, year, month, size, mtime, phash)"
                " VALUES (1, ?, 'au1.pdf', 'Atari User 1', '1', 1985, 5, 1, 1, 'x')", (u,))
    # No. 8 of the second volume of a monthly that began in May 1985 is #20; the other date doesn't add up.
    assert len(missing(con, u, "Atari User Vol. 2 No. 8 (December 1986)", "Atari User Issue 20")[0]) == 1
    assert len(missing(con, u, "Atari User Vol. 2 No. 8 (March 1987)", "Atari User Issue 20")[0]) == 2


def test_name_without_spaces():
    assert sources.parse_offer("Your Sinclair", "YourSinclair80 Aug 1992.pdf")[:4] == ("80", None, 1992, 8)
