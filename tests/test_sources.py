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
