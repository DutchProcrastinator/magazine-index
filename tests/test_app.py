"""Protection of the routes that change something."""
import pytest

from magindex import jobs, wiki, schedule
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
    assert client.get("/series/edge/wiki", params={"lang": "evil.example?"}).status_code == 400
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


def test_slugs(con):  # noqa: F811
    from magindex import slugs
    for name, slug in (("EDGE", "edge"), ("Tips & Tricks", "tips-and-tricks"), ("Élan", "elan"), ("A+", "a-plus"), ("S.W.A.T.Pro", "s-w-a-t-pro"),
                       ("Pix's Origin Adventures", "pixs-origin-adventures"), ("ログイン", "ログイン"), ("!", "untitled")):
        assert slugs.slugify(name) == slugs.slugify(slug) == slug

    def add(name, language, n):
        sid = con.execute("INSERT INTO series (library_id, name, language) VALUES (1,?,?)", (name, language)).lastrowid
        for i in range(n):
            con.execute("INSERT INTO item (library_id, series_id, relpath, title, size, mtime, phash)"
                        " VALUES (1,?,?,'x',1,1,'x')", (sid, f"{sid}/{i}"))
        return sid
    s = slugs.Slugs(con)
    assert s.slug(1) == "edge" and s.find("edge") == 1
    real, big, small = add("Edge 2", "English", 1), add("Edge", "Dutch", 3), add("Edge", "German", 0)
    assert [s.slug(i) for i in (big, real, 1, small)] == ["edge", "edge-2", "edge-3", "edge-4"]
    assert s.find("edge") == big and s.find("nope") is None


def test_series_addresses(client):
    assert client.get("/series/edge").status_code == client.get("/available/edge").status_code == 200
    assert 'href="/series/edge"' in client.get("/").text and 'action="/series/edge/edit"' in client.get("/series/edge").text
    assert client.get("/item/1").text.count('href="/series/edge"')
    for old, new in (("/series/1", "/series/edge"), ("/series/1?sort=size&desc=1", "/series/edge?sort=size&desc=1"),
                     ("/available/1", "/available/edge"), ("/series/1/wiki?q=1", "/series/edge/wiki?q=1")):
        r = client.get(old)
        assert r.status_code == 307 and r.headers["location"] == new
    assert client.get("/series/99").status_code == client.get("/series/nope").status_code == 404
    for ref in ("edge", "1"):       # a form on a page from before
        assert client.post(f"/series/{ref}/edit", data={"publisher": "Future"}).headers["location"] == "/series/edge"


def test_failed_rows_can_be_retried_or_removed(client, con, monkeypatch):  # noqa: F811
    monkeypatch.setattr(schedule, "overview", lambda: [])
    jobs.enqueue(con, [1], "ocr")
    con.execute("INSERT INTO download (source, ident, title, url, name, language, status)"
                " VALUES ('archive.org', 'x', 'X', 'https://example.com', 'X', 'English', 'error')")

    def fail():
        con.execute("UPDATE job SET status='error' WHERE status='queued'")
        con.commit()
    fail()
    page = client.get("/jobs").text
    job = con.execute("SELECT id FROM job").fetchone()[0]
    for path in (f"/jobs/{job}/retry", f"/jobs/{job}/remove", "/jobs/remove-failed", "/downloads/1/retry",
                 "/downloads/1/remove", "/downloads/remove-failed"):
        assert f'action="{path}"' in page
    client.post(f"/jobs/{job}/retry")
    fail()
    for path in ("/jobs/remove-failed", "/downloads/1/remove"):
        assert client.post(path).status_code == 303
    assert "st-error" not in client.get("/jobs").text
