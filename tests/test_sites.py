"""The crawlers of the later sites, on small pieces of their real pages."""
import json
import urllib.error

import pytest

from magindex import db
from magindex.sources import sites
from magindex.sources.catalog import Page, Robots, Site


class SavedSite(Site):
    """Answers from saved pages: path or path?query -> text."""

    def get(self, path, query=""):
        key = f"{path}?{query}" if query else path
        if key not in self.pages:
            raise urllib.error.HTTPError(key, 404, "", {}, None)
        return Page(path, self.pages[key])


def crawl(name, pages):
    real = sites.SITES[name]
    s = SavedSite(name, real.base, real.crawl, files=real.files, downloads=real.downloads)
    s.pages, s._robots = pages, Robots("")
    return [(e.ident, e.title, e.language) for e in s.crawl(s) if e.usable]


@pytest.mark.parametrize("stem,want", [
    ("Apple Orchard-V1 N1-MAR APR_1980", ("1", 1, 1980, 3)),
    ("softalkv1n01sep1980", ("1", 1, 1980, 9)),
    ("washingtonapplepijournal1982v4no5may82", ("5", 4, 1982, None)),
    ("Hardcore Computist_issue 07", ("7", None, None, None)),
    ("2600_1-10", ("10", 1, None, None)),
    ("inCider 84-04", (None, None, 1984, 4)),
    ("1980_02", (None, None, 1980, 2)),
])
def test_dir_read(stem, want):
    r = sites.dir_read(stem)
    assert (r.issue, r.volume, r.year, r.month) == want


def test_dir_read_yymm():
    r = sites.dir_read("mp8402", yymm=True)
    assert (r.issue, r.year, r.month) == (None, 1984, 2)
    assert sites.dir_read("mp8402").year is None
    r = sites.dir_read("Call Myarc 0587", yymm=True)
    assert (r.issue, r.year, r.month) == (None, 1987, 5)
    r = sites.dir_read("hcmv4#5", yymm=True)
    assert (r.issue, r.volume, r.year) == ("5", 4, None)


def test_usmodernist():
    assert crawl("usmodernist.org", {
        "library.htm": '<a href="index-ar.htm"><img></a><a href="index-gone.htm">x</a><a href="needed.htm">x</a>',
        "index-ar.htm": '<title>Architectural Record | USModernist Library</title>1891: <a href="AR/AR-1891-07-09.pdf"> Jul-Sep</a>'
                        '<a href="AR/AR-1950-01.pdf"> Jan</a><a href="AR/ARMidCenturyHousesTechnical.pdf"> TechManual</a>',
    }) == [("AR/AR-1891-07-09.pdf", "Architectural Record (July 1891)", "English"),
           ("AR/AR-1950-01.pdf", "Architectural Record (January 1950)", "English")]


def test_luminist():
    files = sites.LUM_FILES
    text = (f'<img alt="Air Wonder Stories, July 1929" src="https://luminist.org/archives/SF//AWS_1929_07.jpg">'
            f'<img alt="Dime Western Magazine, September 1, 1934" src="x/DWM_1934_09_01.jpg">'
            f'<img alt="Castle of Frankenstein #1" src="x/COF_1962_n01.jpg">'
            f'<a href="{files}/SF/AWS_1929_07.pdf">JULY 1929</a><a href="{files}/SF/DWM_1934_09_01.pdf">x</a>'
            f'<a href="{files}/SF/COF_1962_n01.pdf">x</a><a href="{files}/SF/ACO_1943_1.pdf">no cover, no name</a>')
    pages = {f"archives/{p}": "" for p in sites.LUM_PAGES} | {"archives/SF/": text}
    assert [t for _, t, _ in crawl("luminist.org", pages)] == [
        "Air Wonder Stories (July 1929)", "Dime Western Magazine (1 September 1934)", "Castle of Frankenstein Issue 1 (1962)"]


def test_files_on_another_host(monkeypatch, tmp_path):
    monkeypatch.setattr(db, "DATA_DIR", tmp_path)
    s = sites.SITES["luminist.org"]
    assert s.file_url("SF/A B_1929_07.pdf") == sites.LUM_FILES + "/SF/A%20B_1929_07.pdf"
    assert sites.SITES["bitsavers.org"].file_url("a b.pdf") == "https://bitsavers.org/a%20b.pdf"


def test_atarimania():
    li = ('<li class="x"><p class="a">Issue 09</p><p class="b">March / April - 1990</p>'
          '<a href="https://www.atarimania.com/mags/pdf/8-16-issue-09.pdf">PDF</a></li>')
    assert crawl("atarimania.com", {
        "magazines": '<a href="/magazines">All</a><a href="/magazines/118"><img></a>',
        "magazines/118": f"<h1 class='x'>8:16</h1><ul>{li}<li><p>Issue 10</p><p>May - 1990</p></li></ul>",
    }) == [("mags/pdf/8-16-issue-09.pdf", "8:16 Issue 9 (March 1990)", "English")]


def test_fanac():
    page = ("<!--name-->Hyphen<!--name--><!--loc-->UK: Belfast<!--loc--><TABLE><TR><TH>Issue</TH><TH>Whole</TH><TH>Month</TH>"
            "<TH>Year</TH></TR><TR><TD><a href=\"Hyphen02.pdf\">Hyphen 2</A></TD><TD CLASS='left'>2</TD><TD CLASS='left'>"
            "September</TD><TD>1952</TD></TR><TR><TD><a href=\"Hyphen03.html\">Hyphen 3</A></TD><TD>3</TD></TR></TABLE>")
    mixed = ('<!--name-->1 issue<!--name--><TABLE><TR><TH>Issue</TH><TH>Month</TH><TH>Year</TH></TR><TR><TD>'
             '<a href="abanico_2.pdf">Abanico 2</a></TD><TD>November</TD><TD>1961</TD></TR></TABLE>')
    assert crawl("fanac.org", {
        "fanzines/Classic_Fanzines.html": '<a href="A/">"A"</a><a href="Hyphen/">Hyphen</a><a href="1_Issue-Maybe_More_to_Come/">1</a>',
        "fanzines/Hyphen/": page, "fanzines/1_Issue-Maybe_More_to_Come/": mixed,
    }) == [("fanzines/Hyphen/Hyphen02.pdf", "Hyphen Issue 2 (September 1952)", "English"),
           ("fanzines/1_Issue-Maybe_More_to_Come/abanico_2.pdf", "Abanico Issue 2 (November 1961)", None)]


def test_open_folders():
    root = "repo/Documents/Magazines/"
    assert crawl("colorcomputerarchive.com", {
        root: '<a href="?C=N">Name</a><a href="/repo/">Up</a><a href="Rainbow%2C%20The/">x</a><a href="Trace%20(fr)/">x</a>'
              '<a href="Info%20CoCoNut%20(Dutch)/">x</a>',
        root + "Rainbow, The/": '<a href="The%20Rainbow%20Vol.%2001%20No.%2001%20-%20July%201981.pdf">x</a><a href="cover.jpg">x</a>',
        root + "Info CoCoNut (Dutch)/": '<a href="Info%20CoCoNut%201985-03.pdf">x</a>',
    }) == [(root + "Rainbow, The/The Rainbow Vol. 01 No. 01 - July 1981.pdf", "The Rainbow Vol. 1 No. 1 (July 1981)", "English"),
           (root + "Info CoCoNut (Dutch)/Info CoCoNut 1985-03.pdf", "Info CoCoNut (March 1985)", "Dutch")]


def test_1000bit():
    view = '<a href="/js/web/viewer.html?file=%2Friviste%2F80micro%2F1980%5F01%2Epdf#zoom=page-fit">Magazine</a>'
    assert crawl("1000bit.it", {
        "support/riviste/testate.asp": '<a href="rivista.asp?id=84">80 Micro</a><a href="rivista.asp?id=12">Applicando</a>',
        "support/riviste/rivista.asp?id=84": view + view,
    }) == [("riviste/80micro/1980_01.pdf", "80 Micro (January 1980)", "English")]


def test_militaire_spectator():
    row = ('<div class="views-row"><time datetime="1986-09-01T12:00:00Z">1986</time> - Nummer: 9</span>'
           '<a href="/sites/default/files/uitgaven/inhoudsopgave/1986-0403.PDF">INHOUD</a>'
           '<a href="/sites/default/files/bestanden/uitgaven/MS%201986-09.pdf">Download</a></div>')
    assert crawl("militairespectator.nl", {"uitgaven?page=0": row + '<a href="?page=1" rel="next">', "uitgaven?page=1":
                                           row.replace("1986-09", "1986-08").replace("Nummer: 9", "Nummer: 8")}) == [
        ("sites/default/files/bestanden/uitgaven/MS 1986-09.pdf", "Militaire Spectator Issue 9 (September 1986)", "Dutch"),
        ("sites/default/files/bestanden/uitgaven/MS 1986-08.pdf", "Militaire Spectator Issue 8 (August 1986)", "Dutch")]


def test_onze_luchtmacht():
    base = "https://onzeluchtmacht.nl/wp-content/uploads/"
    titles = ["26440-OL Magazine #6 2026-Web", "OL_0320_Web", "1905", "OL1906", "Jaarrekening 2025", "OL 1-2026 cover", "2001"]
    found = [{"title": {"rendered": t}, "source_url": f"{base}{n}.pdf"} for n, t in enumerate(titles)]
    got = crawl("onzeluchtmacht.nl", {"wp-json/wp/v2/media?mime_type=application/pdf&per_page=100&page=1": json.dumps(found)})
    assert [t for _, t, _ in got] == [f"Onze Luchtmacht Issue {n} ({y})" for n, y in
                                      ((6, 2026), (3, 2020), (5, 2019), (6, 2019), (1, 2020))]


def test_hp_journal():
    assert crawl("hparchive.com", {"hp_journals": '<tr> <td class="e">1</td> <td>2</td> <td>Oct</td> <td>'
                                   '<a href="https://hparchive.com/Journals/HPJ-1949-10.pdf">1949</a></td> </tr>'}) == [
        ("Journals/HPJ-1949-10.pdf", "Hewlett-Packard Journal Vol. 1 No. 2 (October 1949)", "English")]


def test_tpug():
    assert crawl("tpug.ca", {"archives/": '<a href="/tpug-media/tpugmag/TPUG_Issue_07.pdf">#7 – October 1984 – Laser Art</a>'
                             '<a href="/tpug-media/other/x.pdf">#1 – May 1984</a>'}) == [
        ("tpug-media/tpugmag/TPUG_Issue_07.pdf", "TPUG Magazine Issue 7 (October 1984)", "English")]


def test_muzines_is_look_only():
    img = "<img data-toggle='' title='Electronic Soundmaker (ES)' src='x'>"
    assert crawl("muzines.co.uk", {"mags": f"<a href='/mags/es'>{img}</a><a href='/mags/needed'>Needed</a>",
                                   "mags/es": "<a href='/mags/es/83/09/736'>ES Sep 83</a><a href='/mags/es'>x</a>"}) == [
        ("mags/es/83/09/736", "Electronic Soundmaker (September 1983)", "English")]
    assert not sites.SITES["muzines.co.uk"].downloads
