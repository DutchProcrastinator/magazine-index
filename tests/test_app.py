"""Protection of the routes that change something."""
import pytest

from magindex import jobs, wiki
from tests.test_meta import con  # noqa: F401

EVIL = {"origin": "https://evil.example"}


@pytest.fixture
def client(con, monkeypatch):  # noqa: F811
    TestClient = pytest.importorskip("fastapi.testclient").TestClient
    monkeypatch.setenv("MAGINDEX_NO_RUNNER", "1")
    from magindex import app
    monkeypatch.setattr(app, "con", lambda: con)
    return TestClient(app.app, follow_redirects=False)


def test_no_write_from_another_site(client):
    from fastapi.routing import APIRoute
    from magindex import app
    posts = [r.path for r in app.app.routes if isinstance(r, APIRoute) and "POST" in r.methods]
    assert len(posts) > 30 and "/settings/library" in posts and "/scan" in posts
    for path in posts:
        url = path.replace("{item_id}", "1").replace("{series_id}", "1").replace("{job_id}", "1").replace("{download_id}", "1")
        assert client.post(url, headers=EVIL).status_code == 403, path


@pytest.mark.parametrize("headers, ok", [
    ({"origin": "http://testserver"}, True), ({"origin": "null"}, False), ({"origin": "http://["}, False),
    ({"sec-fetch-site": "same-origin"}, True), ({"sec-fetch-site": "cross-site"}, False),
    ({"referer": "http://testserver/item/1"}, True), ({"referer": "https://evil.example/"}, False),
    ({}, True)])      # the workers
def test_same_site(client, headers, ok):
    r = client.post("/item/1/mark", data={"what": "later"}, headers=headers)
    assert r.status_code == (303 if ok else 403)


def test_back_stays_here(client):
    same = {"origin": "http://testserver"}
    for referer, to in (("https://evil.example/x", "/item/1"), ("http://testserver/series/1?dir=a", "http://testserver/series/1?dir=a"),
                        ("//evil.example", "/item/1"), ("javascript:alert(1)", "/item/1")):
        r = client.post("/item/1/mark", data={"what": "later"}, headers={**same, "referer": referer})
        assert r.headers["location"] == to


def test_delete_with_nothing_selected(client, con):  # noqa: F811
    assert client.post("/items/bulk", data={"delete": "1"}).status_code == 303
    assert client.post("/series/delete").headers["location"] == "/"
    assert con.execute("SELECT COUNT(*) FROM deletion").fetchone()[0] == 0


def test_wikipedia_host(client, monkeypatch):
    asked = []
    monkeypatch.setattr(wiki.urllib.request, "urlopen", lambda *a, **k: asked.append(a) or 1 / 0)
    assert client.get("/series/1/wiki", params={"lang": "evil.example?"}).status_code == 400
    assert client.post("/series/1/wiki", data={"title": "x", "lang": "evil.example?"}).status_code == 400
    with pytest.raises(ValueError):
        wiki.search("x", "evil.example/")
    assert not asked


def test_only_a_post_claims_a_job(client, con):  # noqa: F811
    con.execute("INSERT INTO item_ocr (item_id, status) VALUES (1, 'done')")
    jobs.enqueue(con, [1], "summary")

    def status():
        return con.execute("SELECT status FROM job").fetchone()[0]
    assert client.get("/api/jobs/summary/next").status_code == 405 and status() == "queued"
    assert client.post("/api/jobs/summary/next", json={}).json()["item_id"] == 1 and status() == "running"
    jobs.release(con, 1)
    assert client.get("/api/jobs/summary/next", headers={"user-agent": "Python-urllib/3.14"}).json()["item_id"] == 1
