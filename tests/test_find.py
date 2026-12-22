import pytest

from magindex.sources import archive_org, find
from tests.test_meta import con  # noqa: F401  (fixture: EDGE #42 Feb 1997)


@pytest.mark.parametrize("title,name", [
    ("BYTE 1993 01", "BYTE"),
    ("BYTE Vol 10-09 1985-09 10th Anniversary Issue", "BYTE"),
    ("BYTE JUNE 1981", "BYTE"),
    ("Popular Mechanics 1920-08: Vol 34 Iss 2", "Popular Mechanics"),
    ("Popular Mechanics ~ 1979", "Popular Mechanics"),
    ("Popular Mechanics", "Popular Mechanics"),
    ("Amiga Byte 59", "Amiga Byte"),
    ("Kijk 2009 9", "Kijk"),
    ("Commodore 64 Magazine Issue 3", "Commodore 64 Magazine"),
    ("3DO Magazine 04 (1995)", "3DO Magazine"),
    ("1984", "1984"),
    ("1935 to 1939 Popular Science Magazine", "Popular Science Magazine"),
    ("Life 1950-1959", "Life"),
])
def test_magazine_name(title, name):
    assert find.magazine_name(title) == name


def test_parse_years():
    assert find.parse_years(" ") is None
    assert find.parse_years("1985") == (1985, 1985)
    assert find.parse_years("1990-1985") == (1985, 1990)
    for bad in ("85", "abc", "1985-", "0001-9999"):
        with pytest.raises(ValueError):
            find.parse_years(bad)


def test_query_has_no_operators():
    assert find.words_of('kijk" OR (title:*) o\'reilly') == ["kijk", "OR", "title", "o'reilly"]
    assert archive_org.find_query(["OR"]).startswith('title:"OR" AND ')


def fake(monkeypatch, docs, total=None):
    calls = []

    def f(words, years=None):
        calls.append(words)
        return [archive_org.hit_from(d) for d in docs], total or len(docs)
    monkeypatch.setattr(archive_org, "find", f)
    monkeypatch.setattr(find, "_cache", {})
    return calls


def doc(ident, title, **kw):
    return {"identifier": ident, "title": title, **kw}


def test_find_groups_and_status(con, monkeypatch):  # noqa: F811
    calls = fake(monkeypatch, [
        doc("a", "Edge Issue 43 (March 1997)", language="eng"), doc("b", "Edge 042"),
        doc("c", "Metal Edge May 1995"), doc("d", "Metal Edge June 1995"), doc("e", "Metal Edge July 1995"),
        doc("f", "Edge 044", language="German"), doc("g", "Metal Edge 1995: Vol 3 Index")], total=9000)
    r = find.find(con, "edge")
    assert [(g["name"], len(g["rows"]), len(g["series"])) for g in r["groups"]] == [("EDGE", 2, 1), ("Metal Edge", 3, 0)]
    assert {h.offer.ident: st for h, st in r["groups"][0]["rows"]} == {"a": "missing", "b": "have"}
    assert r["groups"][1]["years"] == (1995, 1995)
    assert r["capped"] == [("archive.org", 7, 9000)]
    assert find.find(con, "Edge", language="any", hide_have=True)["shown"] == 5
    assert len(calls) == 1   # the second search came from the cache


def test_find_years_and_dates(con, monkeypatch):  # noqa: F811
    fake(monkeypatch, [doc("a", "Life 1936-11"), doc("b", "Life", date="1950-05-01T00:00:00Z"), doc("c", "Life")])
    rows = find.find(con, "life", years=(1940, 1960))["groups"][0]["rows"]
    assert [(h.offer.ident, h.offer.year, h.offer.month) for h, _ in rows] == [("b", 1950, 5), ("c", None, None)]


def test_source_down(con, monkeypatch):  # noqa: F811
    def f(words, years=None):
        raise OSError("timed out")
    monkeypatch.setattr(archive_org, "find", f)
    monkeypatch.setattr(find, "_cache", {})
    r = find.find(con, "byte")
    assert r["errors"] == [("archive.org", "timed out")] and not r["groups"]
