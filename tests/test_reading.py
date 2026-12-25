import json

import pytest

from magindex import reading
from tests.test_meta import con  # noqa: F401  (fixture: items 1 and 2)


def get(con, i=1):  # noqa: F811
    return con.execute("SELECT * FROM reading WHERE item_id=?", (i,)).fetchone()


def test_newest_report_wins(con):  # noqa: F811
    assert reading.save(con, 1, 10, 100, at=2000)
    assert not reading.save(con, 1, 50, 100, at=1000)      # an old report handed in late
    assert get(con)["page"] == 10
    assert reading.save(con, 1, 5, 100, at=3000) and get(con)["page"] == 5
    assert not reading.save(con, 99, 1, 10) and not reading.save(con, 1, 0, 0)
    reading.save(con, 1, 500, 100, at=10 ** 15)            # a clock far ahead must not block later reports
    assert get(con)["page"] == 99 and get(con)["updated_at"] <= reading.now()


def test_done_stays_until_marked_unread(con):  # noqa: F811
    reading.mark(con, [1], "later")
    reading.save(con, 1, 95, 100)
    assert get(con)["done"] and not get(con)["later"]
    reading.save(con, 1, 3, 100)
    assert get(con)["done"] and [r["id"] for r in reading.shelf(con, "done")] == [1] and not reading.shelf(con, "now")
    reading.mark(con, [1], "unread")
    assert get(con) is None


def test_shelves(con):  # noqa: F811
    reading.save(con, 1, 0, 100)
    assert not reading.shelf(con, "now")                   # only opened
    reading.save(con, 1, 1, 100)
    reading.mark(con, [2, 77], "later")
    assert [r["id"] for r in reading.shelf(con, "now")] == [1]
    assert [r["id"] for r in reading.shelf(con, "later")] == [2]
    con.execute("UPDATE item SET missing=1 WHERE id=1")
    assert not reading.shelf(con, "now")


def test_routes(con, monkeypatch):  # noqa: F811
    TestClient = pytest.importorskip("fastapi.testclient").TestClient
    monkeypatch.setenv("MAGINDEX_NO_RUNNER", "1")
    from magindex import app
    monkeypatch.setattr(app, "con", lambda: con)
    c = TestClient(app.app)
    assert "Nothing yet" in c.get("/reading").text and "Continue reading" not in c.get("/").text
    assert c.post("/api/progress", content=json.dumps({"id": 1, "page": 4, "total": 100})).json() == {"stored": 1}
    assert c.post("/api/progress", content=json.dumps([{"id": 1, "page": 5, "total": 100, "t": 1}, {"id": 9, "page": 0,
                                                       "total": 5}])).json() == {"stored": 0}
    for bad in ("", "7", "[3]", '{"id": 1}', '{"id": 1, "page": "x", "total": 3}'):
        assert c.post("/api/progress", content=bad).status_code == 400
    assert "Page 5 of 100" in c.get("/reading").text and "Continue reading" in c.get("/").text
    assert "Continue (page 5/100)" in c.get("/item/1").text
    assert "width:5%" in c.get("/series/1").text
    # Reset from the front page: back to unread, and still on the Read later list
    c.post("/item/1/mark", data={"what": "later"})
    assert "Reset progress" in c.get("/").text and "Reset progress" in c.get("/item/1").text
    r = c.post("/item/1/mark", data={"what": "unread"}, headers={"referer": "http://testserver/"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].endswith("/")
    assert "Continue reading" not in c.get("/").text and "Reset progress" not in c.get("/item/1").text
    assert [r["id"] for r in reading.shelf(con, "later")] == [1]
    c.post("/item/1/mark", data={"what": "read"})
    assert "Read again" in c.get("/item/1").text and 'class="card read"' in c.get("/series/1").text
    page = c.get("/reading").text
    assert "Up next" in page and "/read/2" in page         # the issue after the finished one
    c.post("/items/bulk", data={"id": ["1", "2"], "mark": "unread"})
    assert "Nothing yet" in c.get("/reading").text
    assert c.post("/item/1/mark", data={"what": "x"}).status_code == 400
    # OPDS: the same lists for reader apps
    con.execute("UPDATE item SET page_count=100, format='zip' WHERE id=1")
    reading.save(con, 1, 4, 100)
    reading.mark(con, [2], "later")
    feed = c.get("/opds/reading/now").text
    assert 'pse:count="100" pse:lastRead="5"' in feed and "urn:magindex:item:2" not in feed
    assert "urn:magindex:item:2" in c.get("/opds/reading/later").text and "/opds/reading/now" in c.get("/opds").text
    assert c.get("/opds/reading/x").status_code == 404
    from xml.etree import ElementTree
    ElementTree.fromstring(feed)


def test_single_page(con):  # noqa: F811
    reading.save(con, 1, 0, 1)
    assert get(con)["done"]
    con.execute("UPDATE item SET format='epub' WHERE id=2")                       # one chapter: has to be scrolled
    reading.save(con, 2, 0, 1, pos=0.2)
    assert not get(con, 2)["done"]
    reading.save(con, 2, 0, 1, pos=1)
    assert get(con, 2)["done"]
