import json
import os
import tempfile

import pytest


@pytest.fixture
def con(monkeypatch):
    d = tempfile.mkdtemp()
    monkeypatch.setenv("MAGINDEX_DATA", d)
    import importlib
    from magindex import db
    importlib.reload(db)
    monkeypatch.setattr(db, "DB_PATH", __import__("pathlib").Path(d) / "t.sqlite")
    db.init()
    c = db.connect()
    sid = c.execute("INSERT INTO series (library_id, name, language) VALUES (1, 'EDGE', 'English')").lastrowid
    for rel in ("! English/EDGE/EDGE Issue 042 (February 1997).cbz", "! Dutch/Power Unlimited/jaargangen/15/161.PDF"):
        c.execute("INSERT INTO item (library_id, series_id, relpath, title, size, mtime, phash) VALUES (1,?,?,?,1,1,'x')",
                  (sid, rel, rel))
    from magindex import meta
    for i in (1, 2):
        meta.apply(c, i)
    return c


def row(c, i):
    return c.execute("SELECT * FROM item WHERE id=?", (i,)).fetchone()


def test_parsed_values(con):
    r = row(con, 1)
    assert (r["issue"], r["year"], r["month"], r["date_label"]) == ("42", 1997, 2, "February 1997")


def test_manual_beats_parse_and_reverts(con):
    from magindex import meta
    meta.set_fields(con, 1, {"year": "1998", "tags": "retro, edge ,retro"})
    r = row(con, 1)
    assert (r["year"], r["date_label"], r["tags"]) == (1998, "February 1998", "retro, edge")
    meta.set_fields(con, 1, {"year": "1997"})  # back to auto value -> edit removed
    assert not con.execute("SELECT 1 FROM item_edit WHERE item_id=1 AND field='year'").fetchone()
    assert row(con, 1)["date_label"] == "February 1997"


def test_cover_fills_gaps_and_flags_conflicts(con):
    from magindex import meta
    meta.add_suggestion(con, 2, "cover", {"magazine": "Power Unlimited", "issue": "Nr. 161", "year": 2007,
                                          "month": 4, "cover_date": "april 2007", "cover_story": "God of War II", "cover_lines": ["a", " "]})
    r = row(con, 2)
    assert (r["issue"], r["year"], r["month"], r["date_label"], r["cover_story"]) == ("161", 2007, 4, "April 2007", "God of War II")
    assert json.loads(r["cover_lines"]) == ["a"]
    # filename says 1997 / #42; cover disagrees -> conflict, filename kept
    meta.add_suggestion(con, 1, "cover", {"magazine": "Edge", "issue": 43, "year": 1997, "month": 3,
                                          "cover_date": "March 1997"})
    r = row(con, 1)
    assert (r["issue"], r["month"]) == ("42", 2)
    s = con.execute("SELECT conflict FROM suggestion WHERE item_id=1").fetchone()
    assert sorted(json.loads(s["conflict"])) == ["issue", "month"]  # "series EDGE" matches "Edge"
    meta.accept(con, 1, "month")
    assert row(con, 1)["month"] == 3
    meta.dismiss(con, 1, "issue")
    assert con.execute("SELECT conflict FROM suggestion WHERE item_id=1").fetchone()[0] is None


def test_series_mismatch(con):
    from magindex import meta
    meta.add_suggestion(con, 1, "cover", {"magazine": "PC Zone", "issue": 42, "year": 1997, "month": 2})
    assert json.loads(con.execute("SELECT conflict FROM suggestion WHERE item_id=1").fetchone()[0]) == ["magazine"]
    # a special carries its own title: no title conflict
    meta.set_fields(con, 1, {"kind": "special"})
    assert con.execute("SELECT conflict FROM suggestion WHERE item_id=1").fetchone()[0] is None


def test_gaps_and_dates():
    from magindex import meta
    items = [{"issue": str(n), "volume": None, "year": None, "kind": None} for n in (1, 2, 3, 5, 6, 9, 9)]
    items.append({"issue": "10", "volume": None, "year": 1999, "kind": "special"})
    g = meta.series_gaps(items)
    assert (g["first"], g["last"], g["missing_text"], g["dupes"], g["unknown_year"]) == (1, 9, "4, 7–8", [9], 7)
    out = meta.derive_dates([{"issue": "161"}, {"issue": "173"}, {"issue": "149"}], 161, 2007, 4, 12)
    assert [(y, m) for _, y, m in out] == [(2007, 4), (2008, 4), (2006, 4)]
    out = meta.derive_dates([{"issue": "12"}, {"issue": "13"}], 0, 2000, 1, 13)
    assert [(y, m) for _, y, m in out] == [(2000, 12), (2001, 1)]


def test_cover_date_must_back_up_year():
    from magindex import meta
    assert meta.cover_values({"year": 1993, "month": 11, "cover_date": None})["year"] is None
    v = meta.cover_values({"year": 1993, "month": 11, "cover_date": "Winter 1993"})
    assert (v["year"], v["month"]) == (1993, None)  # winter -> 12, not 11
    v = meta.cover_values({"year": 1995, "month": 6, "cover_date": "Zomer 1995"})
    assert (v["year"], v["month"]) == (1995, 6)


def test_identical_removed_files_all_flagged_missing(con, tmp_path):
    from magindex import scan
    for name in ("A (1).zip", "A (2).zip", "B.cbz"):
        (tmp_path / name).write_bytes(b"same")
    lib = {"id": 1, "root": str(tmp_path)}
    scan.scan_library(con, lib)
    (tmp_path / "A (1).zip").unlink()
    (tmp_path / "A (2).zip").unlink()
    stats = scan.scan_library(con, lib)
    assert stats["missing"] == 2 and stats["moved"] == 0
    (tmp_path / "C.cbz").write_bytes(b"same")  # same content as a missing one: a move
    assert scan.scan_library(con, lib)["moved"] == 1


def test_genres_have_no_commas():
    from magindex import db
    assert not [g for gs in db.GENRES.values() for g in gs if "," in g]


def test_neighbours_disprove_cover_misreads():
    from magindex import meta

    def it(i, issue, year, month, cover=None, kind=None):
        return {"id": i, "issue": issue, "year": year, "month": month, "kind": kind,
                "sdata": json.dumps(cover) if cover else None}

    def cover(issue, year, month, date):
        return {"issue": issue, "year": year, "month": month, "cover_date": date}

    run = [it(1, "93", 1996, 6), it(3, "95", 1996, 8)]
    assert meta.disproved(run + [it(2, "94", 1996, 7, cover(94, 1998, 7, "July 1998"))]) == {2: {"year"}}
    assert meta.disproved(run + [it(2, "94", 1996, 7, cover(7, 1996, 7, "July 1996"))]) == {2: {"issue"}}
    # only the month differs: still for the user
    assert meta.disproved(run + [it(2, "94", 1996, 7, cover(94, 1996, 8, "August 1996"))]) == {}
    turn = [it(1, "5", 1994, 11), it(3, "7", 1995, 1)]
    assert meta.disproved(turn + [it(2, "6", 1994, 12, cover(6, 1995, 1, "January 1995"))]) == {}
    # the filename itself doesn't fit between its neighbours: nothing is settled
    assert meta.disproved(run + [it(2, "94", 1998, 7, cover(94, 1996, 7, "July 1996"))]) == {}
    # no neighbour on one side, or a special
    assert meta.disproved(run + [it(2, "96", 1996, 9, cover(9, 1998, 9, "Sept 1998"))]) == {}
    assert meta.disproved(run + [it(2, "94", 1996, 7, cover(7, 1996, 7, "July 1996"), "special")]) == {}


def test_cover_misreads_that_are_no_conflict():
    eff = {"issue": "49", "year": 1998, "month": 7}
    assert meta_conflicts(eff, {"issue": "7", "year": 1998, "month": 7}) == []        # the month
    assert meta_conflicts(eff, {"issue": "8", "year": 1998, "month": 7}) == ["issue"]
    for name in ("Computer + Video Games", "Computer & Video Games", "RetroMags.com", "null"):
        assert meta_conflicts(eff, {}, "Computer and Video Games", name) == []
    assert meta_conflicts(eff, {}, "Computer and Video Games", "Edge") == ["magazine"]


def meta_conflicts(eff, sugg, series=None, magazine=None):
    from magindex import meta
    return meta.conflicts(eff, sugg, set(), series, magazine)


def test_years_before_1950(con):
    from magindex import meta
    con.execute("UPDATE item SET relpath='! English/Radio News/Radio News Issue 003 (March 1923).pdf' WHERE id=1")
    meta.apply(con, 1)
    assert (row(con, 1)["year"], row(con, 1)["month"], row(con, 1)["date_label"]) == (1923, 3, "March 1923")
    meta.set_fields(con, 2, {"year": "1899"})
    assert row(con, 2)["year"] == 1899
    assert meta.norm("year", 23) is None and meta.norm("year", 9999) is None
