import pytest

from magindex import db, download, sources
from magindex.sources import catalog, find, sites
from magindex.sources.catalog import Entry, Page, Robots, Site, read
from tests.test_meta import con  # noqa: F401  (fixture: EDGE #42 Feb 1997)


@pytest.mark.parametrize("text,want", [
    ("Electronics_V42_N25_19691208", ("25", 42, 1969, 12)),
    ("BSTJ_V42N02_196303", ("2", 42, 1963, 3)),
    ("197711_Byte_Magazine_Vol_02-11_Real_Time_Clocks", ("11", 2, 1977, 11)),
    ("Personal-Computer-World-Vol.1-No.1-S-OCR", ("1", 1, None, None)),
    ("PCW-1982-07-S-OCR", (None, None, 1982, 7)),
    ("PC Zone 1 (April 1993)", ("1", None, 1993, 4)),
    ("nr. 3 – jul/aug 1985", ("3", None, 1985, 7)),
    ("nr. 92 – mrt/apr/mei 2000", ("92", None, 2000, 3)),
    ("via satellite volume xi number 12 december 1996", ("12", 11, 1996, 12)),
    ("computes gazette issue 38 vol 4 no 8 august 1986", ("38", None, 1986, 8)),
    ("Radio-Craft-Cover", (None, None, None, None)),
])
def test_read(text, want):
    r = read(text)
    assert (r.issue, r.volume, r.year, r.month) == want


def test_robots():
    r = Robots("User-agent: *\nAllow: /\n\nUser-agent: GPTBot\nDisallow: /\n\nUser-agent: *\nCrawl-delay: 10\n"
               "Disallow: /hd2/\nDisallow: /*.zip$\n")
    assert r.delay == 10
    assert r.allows("/UK/a.pdf") and not r.allows("/hd2/a.pdf") and not r.allows("/x/a.zip")
    assert not Robots("User-agent: a\nUser-agent: *\nDisallow: /").allows("/x")
    assert Robots("").allows("/x")


@pytest.mark.parametrize("path,name", [
    ("UK/Personal-Computer-World/80s/PCW-1982-07-S-OCR.pdf", "Personal Computer World"),
    ("Archive-Electronics-Illustrated/Electronics-Illustrated-1960-01.pdf", "Electronics Illustrated"),
    ("Archive-All-Audio/Sound-on-Sound-UK/1995/Sound-on-Sound-1995-06.pdf", "Sound on Sound"),
    ("Archive-All-Music/Billboard/1900s/BB-1905-04-01.pdf", "Billboard"),
    ("Archive-Early-Radio-Assorted/Wireless-Review-1935-04-S-OCR.pdf", "Wireless Review"),
    ("Archive-All-Audio/Mix-Magazine/90s/90/Mix-1990-01.pdf", "Mix"),
    ("Archive-All-Music/Gavin-Report/60/64/Gavin-1964-07-03.pdf", "Gavin Report"),
    ("Archive-All-Music/Billboard/Early/1890s/Billboard-1894-11.pdf", "Billboard"),
    ("Archive-All-Music/Music-Connection/80/1982-Vol-6/Music-Connection-Volume-06-06-23.pdf", "Music Connection"),
    ("Archive-DX/NRC-DX-News/V05-1937/DXN05_1937-1938_01.pdf", "NRC DX News"),
    ("UK/Radio-Review-1919-1926/Radio-Review-1919-10.pdf", "Radio Review"),
    ("Archive-BC/BC-1948/1948-01-05-BC.pdf", "Broadcasting"),
    ("Archive-Radio-Age-20s/Radio-Age-1922-05.pdf", "Radio Age"),
])
def test_wrh_name(path, name):
    assert sites.wrh_name(path) == name


def test_vintageapple_dates():
    r = sites.va_read("SOFTALK_8204_v2_n08")
    assert (r.issue, r.volume, r.year, r.month) == ("8", 2, 1982, 4)
    assert (sites.va_read("PC_World_0009_September_2000").year, sites.va_read("PC_World_0009_September_2000").month) == (2000, 9)


def test_retromags_entries():
    e = sites.rm_entry("files/file/8898-pc-games-vol-04-no-06-julyaugust-1997/")
    assert (e.name, e.title) == ("PC Games", "PC Games Vol. 4 No. 6 (July 1997)")
    assert sites.rm_entry("files/file/9218-fleet-defender-the-official-strategy-guide-1995-pc/") is None


class FakeSite(Site):
    """Answers from a dict of pages."""
    pages = {}

    def get(self, path, query=""):
        return Page(path, self.pages[path])


@pytest.fixture
def site(con, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setattr(db, "DATA_DIR", tmp_path)
    s = FakeSite("example.org", "https://www.example.org", None)
    s._robots = Robots("User-agent: *\nDisallow: /private/")
    monkeypatch.setitem(find.SOURCES, s.NAME, s)
    return s


def entries(*names):
    return lambda s: [Entry(f"{n}.pdf", (r := read(n)) and n[:r.start].strip(), r) for n in names]


def test_links(site):
    page = Page("a/b.htm", '<a class=x href="c%20d.pdf">Jul</a><a href=\'http://example.org/e.pdf\'><img></a>'
                           '<a href="https://other.net/f.pdf">x</a>')
    assert [(site.path_of(h, page.path), t) for h, t in page.links()] == [("a/c d.pdf", "Jul"), ("e.pdf", ""), (None, "x")]
    assert site.url("a/c d#1.pdf") == "https://www.example.org/a/c%20d%231.pdf"


def test_refresh_and_search(site):
    site.crawl = entries("EDGE 42 (February 1997)", "EDGE 43 (March 1997)", "Metal Edge May 1995", "private/EDGE 44 (April 1997)",
                         "EDGE poster")
    assert site.refresh() == 3
    assert [o.title for o in site.search("EDGE", "English")] == ["EDGE Issue 42 (February 1997)", "EDGE Issue 43 (March 1997)"]
    assert site.search("EDGE", "Dutch") == []
    hits, total = site.find(["edge"], (1997, 1997))
    assert total == 2 and hits[0].source == "example.org"
    site.crawl = entries("EDGE 42 (February 1997)")
    with pytest.raises(RuntimeError):   # a listing that shrinks this much is a broken read
        site.refresh()
    assert len(site.search("EDGE", "English")) == 2


def test_same_magazine_with_other_spacing(site):
    site.crawl = entries("PC World May 1985")
    site.refresh()
    assert len(site.search("PCWorld", "English")) == 1


def test_compare_joins_sites(con, site):  # noqa: F811
    site.crawl = entries("EDGE 43 (March 1997)")
    site.refresh()
    sources.store(con, "example.org", 1, site.search("EDGE", "English"))
    sources.store(con, "retromags.com", 1, [
        sources.Offer("x", "", "EDGE March 1997", "u", None, None, None, 1997, 3, None)])
    (label, offers), = sources.compare(con, 1)["missing"]
    assert label == "#43 · March 1997" and len(offers) == 2


def test_look_only(con, site):  # noqa: F811
    site.crawl = entries("EDGE 43 (March 1997)")
    site.refresh()
    sources.store(con, site.NAME, 1, site.search("EDGE", "English"))
    offers = sources.compare(con, 1)["missing"][0][1]
    pick = [(site.NAME, offers[0]["ident"], "")]
    assert download.best_offer(offers) is not None
    site.downloads = False
    assert download.best_offer(offers) is None
    assert download.enqueue(con, 1, pick) == 0
    with pytest.raises(LookupError):
        site.pick_file(offers[0]["ident"], "", "EDGE", "43", None, 1997, 3)
    site.downloads = True
    assert download.enqueue(con, 1, pick) == 1
    with pytest.raises(LookupError):
        site.pick_file("private/x.pdf", "", "EDGE", "43", None, 1997, 3)


def test_find_knows_other_spelling(con, site):  # noqa: F811
    s = con.execute("INSERT INTO series (library_id, name, language) VALUES (1, 'Tips & Tricks', 'English')").lastrowid
    con.execute("INSERT INTO item (library_id, series_id, relpath, title, issue, year, size, mtime, phash)"
                " VALUES (1, ?, 'tt5', 'x', '5', 1995, 1, 1, 'h')", (s,))
    con.commit()
    site.crawl = entries("Tips Tricks Issue 5 (June 1995)", "Tips Tricks Issue 6 (July 1995)")
    site.refresh()
    r = find.find(con, "tips tricks", source="example.org")
    assert [(g["name"], [st for _, st in g["rows"]]) for g in r["groups"]] == [("Tips & Tricks", ["have", "missing"])]


def test_name_key():
    assert len({sources.name_key(n) for n in ("Tips & Tricks", "Tips and Tricks Magazine", "The Tips Tricks")}) == 1
    assert sources.name_key("Android World") == "androidworld"


def test_number_stuck_to_the_name():
    e = sites.rm_entry("files/file/1-cd-rom-today-006-june-1994/")
    assert (e.name, e.read.issue) == ("CD ROM Today", "6")
