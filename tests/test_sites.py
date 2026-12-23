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


def test_fanac_split_runs():
    for name in ("MT VOID #1-Pre 1990", "MT VOID #2 -1990-1997", "MT VOID - 2010-2020", "MT VOID-2000-2009"):
        assert sites.FANAC_PART_RE.sub("", name) == "MT VOID"
    for name in ("Hyphen", "Fan-1984", "APA-L OO"):
        assert sites.FANAC_PART_RE.sub("", name) == name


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
        "support/riviste/rivista.asp?id=84": "Data:1980/01<br/>&nbsp; n. 1980_01&nbsp;" + view + view,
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


def test_1000bit_entries():
    text = """Data:1983/06/09<br/>&nbsp; n. 013&nbsp;<br/><a href="/js/web/viewer.html?file=%2Friviste%2Fpcn%2Fpcn013%2D09jun1983%2Epdf#zoom=page-fit" target="_blank">Magazine<BR></a>
      <a href="/js/web/viewer.html?file=%2Friviste%2Fpcn%2Fpcn013%2D09jun198344%2D45%2Epdf#zoom">Ajile: Portable state of the art<BR></a>
      Data:1889/03<br/>&nbsp; n. 69_1889&nbsp;<br/><a href="/js/web/viewer.html?file=%2Friviste%2Fg%2Fcompute_gazette_issue_69_1889_mar%2Epdf#z">Magazine</a>
      Data:1981/04<br/>&nbsp; n. 198104&nbsp;<br/><a href="/js/web/viewer.html?file=%2Friviste%2Fp%2Fpracticalcomputing198104_04%2Epdf">Magzine</a>
      Data:1982/01<br/>&nbsp; n. 2&nbsp;<br/><a href="/js/web/viewer.html?file=%2Friviste%2Fp%2Fcut%2Epdf">Only an article</a>"""
    assert [(e.ident, e.title) for e in sites.bit_entries("X", text)] == [
        ("riviste/pcn/pcn013-09jun1983.pdf", "X Issue 13 (9 June 1983)"),
        ("riviste/g/compute_gazette_issue_69_1889_mar.pdf", "X Issue 69 (March 1989)"),
        ("riviste/p/practicalcomputing198104_04.pdf", "X (April 1981)")]


@pytest.mark.parametrize("title,want", [
    ("Horizon Magazine Archive, 1959–1988 | USModernist Library", "Horizon"),
    ("Architects' Journal (AJ) Archive", "Architects' Journal"),
    ("The Architectural Review (UK)", "The Architectural Review (UK)"),
])
def test_usmodernist_name(title, want):
    assert sites.um_name(title) == want


def test_militaire_spectator_month_and_register():
    row = ('<div class="views-row"><time datetime="{d}T12:00:00Z">x</time> Nummer: {n} <a href="/sites/default/files/{f}.pdf">x</a></div>')
    page = row.format(d="2016-01-01", n=12, f="MS 12-2016") + row.format(d="1937-12-01", n=13, f="register 1937") \
        + row.format(d="1832-01-01", n=2, f="ms1832-2")
    assert [e[1] for e in crawl("militairespectator.nl", {"uitgaven?page=0": page})] == [
        "Militaire Spectator Issue 12 (December 2016)", "Militaire Spectator Issue 2 (January 1832)"]


def test_color_computer_archive_names():
    root = "repo/Documents/Magazines/"
    got = crawl("colorcomputerarchive.com", {
        root: '<a href="OSKer, The/">x</a><a href="OS-9 Newsletter/">x</a><a href="Color Computer News/">x</a>',
        root + "OSKer, The/": '<a href="OSKer 1990-05.pdf">x</a>',
        root + "OS-9 Newsletter/": '<a href="OS9NL 90 01.pdf">x</a>',
        root + "Color Computer News/": '<a href="Color Computer News %2303 - September 1891.pdf">x</a>'})
    assert [e[1] for e in got] == ["The OSKer (May 1990)", "OS-9 Newsletter (January 1990)", "Color Computer News Issue 3 (September)"]


def test_sailplane_and_gliding():
    item = "https://sailplaneandgliding.co.uk/archive-item/"
    entry = '<a href="{0}{1}"><div><p class="title">{2}</p></div></a>'
    first = entry.format(item, "a", "Volume 61 No 2 April-May 2010 pdf") + entry.format(item, "i", "Index To Volume 57")
    pages = {"archive/sailplane-gliding": first + '<a href="https://sailplaneandgliding.co.uk/archive/sailplane-gliding/page/2">2</a>',
             "archive/sailplane-gliding/page/2": entry.format(item, "b", "Volume 1 No. 10 Nov 7 1930") + first
             + '<a href="https://sailplaneandgliding.co.uk/archive/sailplane-gliding/page/3">3</a>',
             "archive/sailplane-gliding/page/3": first + '<a href="https://sailplaneandgliding.co.uk/archive/sailplane-gliding/page/4">4</a>',
             "archive-item/a": '<iframe src="https://sailplaneandgliding.co.uk/pdf-viewer?file=x.pdf"></iframe>'
                               '<a href="https://d4q3mclxn4qzu.cloudfront.net/uploads/2021/01/Volume-61.pdf">Download</a>',
             "archive-item/b": '<a href="https://d1w8o7bvg4u42y.cloudfront.net/S & G 9.32GB/Vol 1.pdf">Download</a>'}
    pages |= {f"archive/{c}": "" for c in sites.SG_NAMES if c != "sailplane-gliding"}
    assert [e[:2] for e in crawl("sailplaneandgliding.co.uk", pages)] == [
        ("d4q3mclxn4qzu.cloudfront.net/uploads/2021/01/Volume-61.pdf", "Sailplane & Gliding Vol. 61 No. 2 (April 2010)"),
        ("d1w8o7bvg4u42y.cloudfront.net/S & G 9.32GB/Vol 1.pdf", "Sailplane & Gliding Vol. 1 No. 10 (7 November 1930)")]
    assert sites.SITES["sailplaneandgliding.co.uk"].file_url("d1w8o7bvg4u42y.cloudfront.net/S & G 9.32GB/Vol 1.pdf") == \
        "https://d1w8o7bvg4u42y.cloudfront.net/S%20&%20G%209.32GB/Vol%201.pdf"


def test_studieblad_ptt():
    root = "index.php/publicaties/6-studieblad-ptt"
    year = f"{root}/8-studieblad-ptt-1946"
    got = crawl("telecomerfgoed.nl", {
        root: f'<a href="/{year}">Studieblad PTT 1946</a>',
        year: f'<a href="/{year}?download=57:1946-01">1946 01.pdf</a><a href="/{year}?download=57:1946-01">Download</a>'
              f'<a href="/{year}?download=62:1946-05-middenblad">1946 05 middenblad.pdf</a>'
              f'<a href="/{year}?download=63:1946-06-07">1946 06 07.pdf</a>'})
    assert got == [(f"{year}?download=57:1946-01", "Studieblad PTT (January 1946)", "Dutch"),
                   (f"{year}?download=63:1946-06-07", "Studieblad PTT (June 1946)", "Dutch")]
    s = sites.SITES["telecomerfgoed.nl"]
    assert s.file_url(got[0][0]) == f"https://www.telecomerfgoed.nl/{year}?download=57:1946-01"


def test_gliding_australia():
    links = "".join(f'<a href="/mag/{f}.pdf">x</a>' for f in
                    ("GA-77a", "GA53", "GlidingAustralia-Issue-s-5", "GlidingAustralia_issue-8-", "GFA-Training-Guide"))
    assert [e[1] for e in crawl("glidingaustralia.org", {"past-issues": links})] == [
        f"Gliding Australia Issue {n}" for n in (77, 53, 5, 8)]


@pytest.mark.parametrize("path,ym,want", [
    ("PA/PP-1930-02.pdf", (1930, 2), "Old"),
    ("PA/PA-1945-01.pdf", (1945, 1), "Progressive Architecture"),
    ("PA/PANR-1960-02.pdf", (1960, 2), "Progressive Architecture News Report"),
    ("AA/CAA-1937-07.pdf", (1937, 7), "Old"),
    ("AA/AA-1950-07.pdf", (1950, 7), "Arts & Architecture"),
    ("AJ/AJ-1945-09.pdf", (1945, 9), "Old"),
    ("AJ/A-1990-09.pdf", (1990, 9), "Architecture (AIA)"),
    ("AJ/A-2010-09.pdf", (2010, 9), "Architect (AIA)"),
])
def test_usmodernist_renamed(path, ym, want):
    assert sites.um_renamed(path, "Old", sites.Read(None, None, *ym)) == want


def test_militaire_spectator_file_name_beats_wrong_month():
    row = '<div class="views-row"><time datetime="{d}T12:00:00Z">x</time> Nummer: {n} <a href="/f/{f}">x</a></div>'
    page = row.format(d="1940-12-01", n=6, f="MS 1940-06.pdf") + row.format(d="1945-10-01", n=1, f="MS 1945-01.pdf") \
        + row.format(d="1970-12-01", n=13, f="1970-0000-01-0002.PDF")
    assert [e[1] for e in crawl("militairespectator.nl", {"uitgaven?page=0": page})] == [
        "Militaire Spectator Issue 6 (June 1940)", "Militaire Spectator Issue 1 (October 1945)"]


def test_resume_only_where_the_site_can(monkeypatch):
    sent = {}
    for name, ident in (("telecomerfgoed.nl", "index.php/x?download=57:1946-01"), ("usmodernist.org", "AR/AR-1950-01.pdf")):
        site = sites.SITES[name]
        monkeypatch.setattr(site, "_check", lambda path: None)
        monkeypatch.setattr(site, "_open", lambda url, timeout, headers=None, n=name: sent.update({n: headers}))
        site.open_file(ident, "x.pdf", 1000)
    assert sent == {"telecomerfgoed.nl": None, "usmodernist.org": {"Range": "bytes=1000-"}}


@pytest.mark.parametrize("stem,want", [
    ("TandemSystemsReview_V3N2_Aug87", (3, "2", 1987, 8)),
    ("InsideSolaris_V2N12Dec96", (2, "12", 1996, 12)),
    ("Joystik_Vol1-5_83-Apr", (1, "5", 1983, 4)),
    ("MICRO_Vol41-10_81", (None, "41", 1981, 10)),
    ("ComputerManager_Spring99_V9N1", (9, "1", 1999, 3)),
    ("cryptolog_49", (None, "49", None, None)),
])
def test_vtda_dates(stem, want):
    r = sites.vtda_date(stem, sites.dir_read(stem))
    assert (r.volume, r.issue, r.year, r.month) == want


def a(*hrefs):
    return "".join(f'<a href="{h}">{t}</a>' for h, t in (x if isinstance(x, tuple) else (x, "x") for x in hrefs))


def titles(name, pages):
    return [t for _, t, _ in crawl(name, pages)]


def test_every_genre_is_known():
    from magindex.sources import browse
    assert {s.genre for s in sites.SITES.values()} <= set(browse.GENRES)


def test_sites_with_one_page():
    """The simple ones: file names (and link texts) as they are on the site."""
    assert titles("slac.stanford.edu", {"pubs/beamline/pastissues.html": a(("/pubs/beamline/pdf/97iii.pdf", "Fall 1997, Vol. 27, No. 3 -- Cosmology"))}) \
        == ["Beam Line Vol. 27 No. 3 (September 1997)"]
    assert titles("pyth.eu", {"pythagoras-archief": a("/uploads/Pyth55-1.pdf", "/uploads/Pyth55-3.pdf", "/uploads/Pyth34-56.pdf")}) == [
        "Pythagoras Vol. 55 No. 1 (2015)", "Pythagoras Vol. 55 No. 3 (2016)", "Pythagoras Vol. 34 No. 5 (1995)"]
    assert titles("graflex.org", {"": a("/journal-2008-02.pdf")}) == ["Graflex Journal Issue 2 (2008)"]
    assert titles("cerncourier.com", {"p/magazine/": a("/wp-content/uploads/2024/01/CERNCourier2024JanFeb-digitaledition.pdf")}) \
        == ["CERN Courier (January 2024)"]
    assert titles("oudede.nl", {"zandloper-archief/": a("/x/De-Zandloper-2019-3.pdf")}) == ["De Zandloper Issue 3 (2019)"]
    assert titles("pi4raz.nl", {"razzies/": a(("razzies202612.pdf", "December"))}) == ["RAZzies (December 2026)"]
    assert titles("ayrs.org", {"repository/": a("AYRS%20083A.pdf", "AYRS005.pdf", "AYRS019.all_A5.pdf", "KiaKia.pdf")}) == [
        "AYRS Publications Issue 83", "AYRS Publications Issue 5"]
    assert titles("thekitesociety.org.uk", {"Magazines/Magazine Links": a("http://www.thekitesociety.org.uk/Magazines/K20.pdf")}) \
        == ["The Kiteflier Issue 20"]


def test_query_download():
    got = crawl("pclosmag.com", {"pdf.html": '<a href="download.php?f=2024-03.pdf">x</a>'})
    assert got == [("download.php?f=2024-03.pdf", "PCLinuxOS Magazine (March 2024)", "English")]
    assert sites.SITES["pclosmag.com"].file_url(got[0][0]).endswith("/download.php?f=2024-03.pdf")


def test_eso_messenger():
    link = '<a href="https://www.eso.org/sci/publications/messenger/archive/no.194-mar25/messenger-no194.pdf">x</a>'
    got = crawl("eso.org", {"": '<a href="/193/">x</a>' + link, **{f"{n}/": "" for n in range(1, 194)}})
    assert [t for _, t, _ in got] == ["The Messenger (ESO) Issue 194 (March 2025)"]
    assert sites.SITES["eso.org"].file_url(got[0][0]).startswith("https://www.eso.org/sci/")


@pytest.mark.parametrize("path,want", [
    ("MWL/201804/201804.pdf", (2018, 4)), ("MWL/201304/MWL_0413.pdf", (2013, 4)), ("MWL/dec_11/MWL_1211.pdf", (2011, 12)),
    ("MWL/aug1999.pdf", (1999, 8))])
def test_mariners_weather_log(path, want):
    r = sites.mwl_date(path)
    assert (r.year, r.month) == want


@pytest.mark.parametrize("path,text,want", [
    ("v06n01-jan-03-1942.pdf", "Vol. VI No. 1, 3 January 1942", ("1", 6, 1942, 1, 3)),
    ("Socialist Newsletter no54.pdf", "No. 54, July 1888", ("54", None, 1988, 7, None)),
])
def test_marxists_dates(path, text, want):
    r = sites.mia_read(path, text)
    assert (r.issue, r.volume, r.year, r.month, r.day) == want


def test_weaving():
    root = "patterns/weaving/"
    got = titles("cs.arizona.edu", {
        root + "periodicals.html": '<A HREF="sb.html"><I>Shuttle-Craft Bulletin (12)</I></A> <A HREF="ko.html"><I>Kotiteollisuus Kotiteollissus</I></A>',
        root + "sb.html": '<H2>x</H2>Vol. 2, No. 2 (1918), 44 pages. Posted 1 May 2003. <A HREF="periodicals/sb_2.pdf">PDF</A>'})
    assert got == ["Shuttle-Craft Bulletin Vol. 2 No. 2 (1918)"]


def test_pulpmags():
    assert titles("pulpmags.org", {
        "magazines.html": '<a href="content/view/issues/adventure.html"><img src="x.jpg" alt="Adventure"></a>',
        "content/view/issues/adventure.html": a("/collections/pdf/adv19180818.pdf")}) == ["Adventure (18 August 1918)"]


def test_uscf_is_look_only():
    root = "CL-AND-CR-ALL/"
    got = crawl("uschess.org", {root + "CL-ALL/": a("1975/", "../"), root + "CR-ALL/": a("CR1950/"),
                                root + "CL-ALL/1975/": a("1975_01.pdf", "1975_All.pdf"), root + "CR-ALL/CR1950/": a("CR1950_02.pdf")})
    assert [t for _, t, _ in got] == ["Chess Life (January 1975)", "Chess Review (February 1950)"]
    with pytest.raises(LookupError):
        sites.SITES["uschess.org"].pick_file(got[0][0], "", "", None, None, None, None)


def test_british_go_journal():
    assert titles("britgo.org", {
        "bgj/bgj": '<a href="/bgj/bgj018">BGJ 18</a> Spring 1973 </li><li><a href="/bgj/bgj186">BGJ 186</a> Winter 2018',
        "bgj/bgj018": a("/files/bgj/bgj018.pdf"), "bgj/bgj186": a("/files/bgj/bgj186ber.pdf")}) == ["British Go Journal Issue 18 (March 1973)"]


def test_free_flight():
    f = "/wp-content/uploads/2025/03/"
    assert titles("sac.ca", {"free-flight-magazine-2/": a(
        (f + "ff1973-05.pdf", "1973 / 5 - free flight | vol libre"), (f + "ff-1957-mar-apr.pdf", "1957 Mar - Apr free flight | vol libre"),
        (f + "ff1973-01-apdx01.pdf", "1973 / 1 appendix- free flight"), (f + "FF-Winter-2025.pdf", "Free Flight Vol Libre Winter 2025"),
        (f + "ASCent-2023.pdf", "ASCent 2023"))}) == ["Free Flight Issue 5 (1973)", "Free Flight (March 1957)", "Free Flight (December 2025)"]


def test_bas_speaker():
    f = "pdf/bass/BASS-"
    assert titles("bostonaudiosociety.org", {"bas_speaker.htm": a(*(f + x + ".pdf" for x in (
        "04-1112-760809b", "05-03-7612", "18-04a", "22-02-0599", "25-4")))}) == [
        "The BAS Speaker Vol. 4 No. 11 (August 1976)", "The BAS Speaker Vol. 5 No. 3 (December 1976)", "The BAS Speaker Vol. 18 No. 4",
        "The BAS Speaker Vol. 22 No. 2 (May 1999)", "The BAS Speaker Vol. 25 No. 4"]


def test_l5_news():
    assert titles("nss.org", {"l5-news/": a("/l5-news-1976/", "/l5-news/", "/ad-astra/"), "l5-news-1976/": a(
        "/wp-content/uploads/2017/07/L5-News-1976-01.pdf", "/l5-news-1976/")}) == ["L5 News (January 1976)"]


def test_kitelife():
    post, root = "1993/12/01/kite-lines-vol-10-no-3-winter-1993/", "magazine-archive/publications/"
    assert crawl("kitelife.com", {
        root + "kite-lines/": a("/" + root + "kite-lines/page/2/"), root + "kite-lines/page/2/": a("/" + post), root + "stunt-kite-quarterly/": "", root + "sportkite-news/": "",
        post: a(("/wp-content/uploads/2012/01/Kite-Lines-v10-3.pdf", "Read the full issue"),
                ("/wp-content/uploads/2012/01/Kite-Lines-v10-3.pdf#page=44", "Overdone and Undone (but we had fun) in Verdun p. 44"))}) == [
        ("wp-content/uploads/2012/01/Kite-Lines-v10-3.pdf", "Kite Lines Vol. 10 No. 3 (December 1993)", "English")]


def test_soaring_museum():
    row = '<td class="gridtable thisLeft">{} (PDF; 40429 KB)</td><td class="gridtable thisLeft"><p>x</p></td><td><a href="pdf/newsletter/{}.pdf">x</a></td>'
    assert titles("soaringmuseum.org", {"journal.php": row.format("2010 Vol.32 Ed. 2", "a") + row.format("1989 Spring", "b")}) == [
        "National Soaring Museum Journal Vol. 32 No. 2 (2010)", "National Soaring Museum Journal (March 1989)"]


@pytest.mark.parametrize("stem,want", [
    ("0095-december-1953-wpd", "UCRS Newsletter Issue 95 (December 1953)"),
    ("ucrs-300-71-jan-928", "UCRS Newsletter Issue 300 (January 1971)"),
    ("ucrs-326-327-1973-mar-apr-819", "UCRS Newsletter Issue 326 (March 1973)"),
    ("ucrs-362-1-5-1976-jul-aug-508", "UCRS Newsletter Issue 362 (July 1976)"),
    ("ucrs-4-6-79-nov-dec-941", "Rail and Transit Vol. 4 No. 6 (November 1979)"),
    ("f4839001", "UCRS Newsletter Issue 483 (January 1990)"),
    ("ucrs-bulletin-29-430", None), ("ucrs-1945", None), ("0191-index-to-the-newsletter-1961", None),
])
def test_ucrs(stem, want):
    e = sites.ucrs_entry(f"files/1/{stem}.pdf")
    assert (e and e.title) == want


def test_linux_voice():
    assert titles("linuxvoice.com", {
        "creative-commons-issues/": a("/issues/Linux-Voice-Issue-032.pdf", "http://www.linuxvoice.com/download-linux-voice-issue-1-with-audio/"),
        "download-linux-voice-issue-1-with-audio/": a("/issues/001/Linux-Voice-Issue-001.pdf", "/issues/001/pi1.pdf")}) == [
        "Linux Voice Issue 32 (November 2016)", "Linux Voice Issue 1 (April 2014)"]


def test_faa():
    root = "newsroom/safety-briefing/"
    page = root + "faa-safety-briefing-septemberoctober-2021-0"
    assert titles("faa.gov", {root + "archived-faa-safety-briefing-magazine-issues": a("/" + page), page: a("/sites/faa.gov/files/SepOct2021.pdf")}) \
        == ["FAA Safety Briefing (September 2021)"]


def test_brookhaven():
    root = "bnlweb/pubaf/bulletin/"
    assert crawl("bnl.gov", {root: a("year.php?q=1972"), root + "year.php?q=1972": a("files/1972/19720316.pdf")}) == [
        (root + "files/1972/19720316.pdf", "Brookhaven Bulletin (16 March 1972)", "English")]


def test_size_without_head(monkeypatch):
    """A signed address that only answers GET: the size comes from the range."""
    class Answer:
        headers = {"Content-Range": "bytes 0-0/10416586"}
        __enter__, __exit__ = lambda self: self, lambda self, *e: None

    def answer(url, timeout=60, method="GET", headers=None):
        if method == "HEAD":
            raise urllib.error.HTTPError(url, 403, "", {}, None)
        assert headers == {"Range": "bytes=0-0"}
        return Answer()
    site = sites.SITES["railwaypages.com"]
    monkeypatch.setattr(site, "_check", lambda path: None)
    monkeypatch.setattr(site, "_open", answer)
    assert site.pick_file("files/1/ucrs-300-71-jan-928.pdf", "", "", None, None, None, None)["size"] == 10416586


@pytest.mark.parametrize("name,want", [
    ("Banner of Light", "English"), ("Two Worlds (Manchester)", "English"), ("Brotherhood (Los Angeles)", "English"),
    ("Yoga Union", "English"), ("Ideal Review", "English"), ("New York Echo", "English"), ("Theosophia (Amsterdam)", "Dutch"),
    ("Ster in het Oosten", "Dutch"), ("Revue Spirite", None), ("L'Etincelle", None), ("Union Spirite Bordelaise", None),
    ("Psychische Studien", None), ("Luz (Tampico)", None)])
def test_iapsop_language(name, want):
    assert sites.iap_language(name) == want


def test_iapsop():
    root = "archive/materials/"
    f = f"https://iapsop.com/{root}"
    assert crawl("iapsop.com", {
        root: a((f + "banner_of_light/", "Banner of Light"), (f + "magonia", "Magonia"), (f + "revue_spirite", "Revue Spirite")),
        root + "banner_of_light/": a((f + "banner_of_light/banner_of_light_v20_n21_9_feb_1867.pdf", "Banner Of Light V20 N21 Feb 9 1867"),
                                     ("./banner_of_light_prospectus.pdf", "prospectus")),
        root + "magonia/": a((f + "magonia/magonia_n16_1984_jul.pdf", "Magonia N16 Jul 1984"))}) == [
        (root + "banner_of_light/banner_of_light_v20_n21_9_feb_1867.pdf", "Banner of Light Vol. 20 No. 21 (9 February 1867)", "English"),
        (root + "magonia/magonia_n16_1984_jul.pdf", "Magonia Issue 16 (July 1984)", "English")]


def test_cq_tv_human_power_ecmwf():
    assert titles("batc.org.uk", {"cq-tv/cq-tv-archive/": a("/wp-content/uploads/cq-tv285-1.pdf", "/x/CQTV242-1.pdf", "/x/cq-tv237-June-2012archive.pdf")}) \
        == ["CQ-TV Issue 285", "CQ-TV Issue 242", "CQ-TV Issue 237 (June 2012)"]
    assert titles("ihpva.org", {"hparchive.htm": a(*(f"HParchive/PDF/{x}.pdf" for x in ("08-v2n1-1982", "02-winter-1978", "hp51-2001", "HPindex")))}) \
        == ["Human Power Issue 8 (1982)", "Human Power Issue 2 (December 1978)", "Human Power Issue 51 (2001)"]
    n = "/sites/default/files/elibrary/012026/81713-newsletter-no-186-winter-202526.pdf"
    assert titles("ecmwf.int", {"en/publications/newsletters?page=0": a(n), "en/publications/newsletters?page=1": a(n)}) \
        == ["ECMWF Newsletter Issue 186 (December 2025)"]
