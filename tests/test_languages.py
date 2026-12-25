import pytest

from magindex import db, language_check, languages, trash
from magindex.sources import browse, find, index
from tests.test_browse import BOTH, listed  # noqa: F401  (fixtures)
from tests.test_download import lib  # noqa: F401  (fixture: EDGE #42 and #55, PC Zone #41)
from tests.test_index import con, doc, ix, site  # noqa: F401  (fixtures)

TEXTS = {
    "English": "The new game is out this week and we have played it for you: it is a race against the clock, with cars that"
               " look good but are not as fast as they were in the arcade. You can buy it from your local shop.",
    "Dutch": "Het nieuwe spel is deze week uit en we hebben het voor je gespeeld. De auto's zien er goed uit, maar ze zijn"
             " niet zo snel als in de speelhal. Je kunt het bij de winkel op de hoek kopen, en dat is ook aan te raden.",
    "German": "Das neue Spiel ist diese Woche erschienen und wir haben es für Sie gespielt. Die Autos sehen gut aus, sind"
              " aber nicht so schnell wie in der Spielhalle. Es ist bei dem Händler um die Ecke zu kaufen, auch für den PC.",
    "French": "Le nouveau jeu est sorti cette semaine et nous avons joué pour vous. Les voitures sont belles, mais elles ne"
              " sont pas aussi rapides que dans la salle d'arcade. Il est en vente au magasin du coin avec une notice.",
    "Spanish": "El nuevo juego ha salido esta semana y lo hemos jugado para ti. Los coches se ven bien, pero no son tan"
               " rápidos como en el salón. Lo puedes comprar en la tienda de la esquina por el precio de una revista.",
    "Swedish": "Det nya spelet kom ut den här veckan och vi har spelat det för dig. Bilarna ser bra ut men de är inte så"
               " snabba som i arkadhallen. Det finns att köpa i en butik på hörnet och det är till för alla som har en dator.",
}


@pytest.mark.parametrize("lang", TEXTS)
def test_foreign(lang):
    text = (TEXTS[lang] + "\n") * 12
    wanted = list(languages.BASE)
    assert languages.foreign(text, wanted) == (True, None if lang in wanted else lang)
    assert languages.foreign(text, [*wanted, lang]) == (True, None)
    assert languages.foreign(TEXTS[lang], wanted) == (False, None)                    # too little text
    assert languages.foreign(text + (TEXTS["English"] + "\n") * 12, wanted)[1] is None   # partly English


def test_no_words():
    assert languages.foreign("Sonic 1992 Mario Zelda " * 200, languages.BASE) == (False, None)   # lists of names
    assert languages.foreign("ゲームのひみつ" * 200, languages.BASE) == (True, "Japanese")


def fill(lib, issue, lang):  # noqa: F811
    i = lib.con.execute("SELECT id FROM item WHERE issue=?", (issue,)).fetchone()[0]
    lib.con.execute("INSERT INTO item_ocr (item_id, status) VALUES (?, 'done')", (i,))
    lib.con.executemany("INSERT INTO page_text (item_id, page, text) VALUES (?,?,?)",
                        [(i, n, TEXTS[lang]) for n in range(12)])
    lib.con.commit()
    return i


def work(lib):  # noqa: F811
    while trash.run_next(lib.con):
        pass


def missing(lib):  # noqa: F811
    return {r[0] for r in lib.con.execute("SELECT id FROM item WHERE missing=1")}


def test_check_and_restore(lib, monkeypatch):  # noqa: F811
    monkeypatch.setattr(language_check, "_sample_text", lambda con, item: 1 / 0)
    german, english = fill(lib, "42", "German"), fill(lib, "55", "English")
    lib.con.execute("UPDATE item SET added_at='2020-01-01 00:00:00'")
    assert language_check.run(lib.con, dry_run=True) == 0 and not lib.con.execute("SELECT 1 FROM item_language").fetchone()
    db.set_setting(lib.con, "auto_delete_languages", False)
    assert language_check.run(lib.con) == 0 and [r["id"] for r in language_check.unwanted(lib.con)] == [german]
    languages.enable(lib.con, ["German"])
    db.set_setting(lib.con, "auto_delete_languages", True)
    assert language_check.run(lib.con) == 0
    languages.enable(lib.con, [])
    assert language_check.run(lib.con) == 1
    work(lib)
    assert missing(lib) == {german}
    d = trash.listing(lib.con)[0]["rows"][0]
    assert d["reason"] == "in German"
    trash.request(lib.con, [d["id"]], "restore")
    work(lib)
    assert language_check.run(lib.con) == 0 and not missing(lib)   # the user wants to keep it


def test_new_issues_are_sampled(lib, monkeypatch):  # noqa: F811
    seen = []
    monkeypatch.setattr(language_check, "_sample_text",
                        lambda con, item: seen.append(item["issue"]) or (TEXTS["French"] * 12 if item["issue"] == "42" else ""))
    lib.con.execute("UPDATE item SET added_at='2020-01-01 00:00:00' WHERE issue='41'")   # was here before
    lib.con.execute("UPDATE item SET added_at='2099-01-01 00:00:00' WHERE issue<>'41'")
    assert language_check.run(lib.con) == 1 and sorted(seen) == ["42", "55"]
    work(lib)
    assert language_check.run(lib.con) == 0 and len(seen) == 2     # #55 was unclear: not read every hour
    fill(lib, "55", "French")
    assert language_check.run(lib.con) == 1                        # ... but its OCR text settles it


def test_own_folder_and_unreadable(lib, monkeypatch):  # noqa: F811
    i = fill(lib, "42", "German")
    lib.con.execute("UPDATE series SET language='German' WHERE id=(SELECT series_id FROM item WHERE id=?)", (i,))
    lib.con.commit()
    monkeypatch.setattr(language_check, "_sample_text", lambda con, item: 1 / 0)
    assert language_check.run(lib.con, everything=True) == 0        # in "! German", and two that can't be read
    assert lib.con.execute("SELECT COUNT(*) FROM item_language").fetchone()[0] == 1


def test_index_scope(ix, monkeypatch):  # noqa: F811
    assert "German" not in index.scope() and " ger " in index.scope(["English", "German"])
    calls = site(monkeypatch, [doc("a", "Edge 043", language="eng"), doc("g", "ASM 1990-01", language="ger")])
    index.full(ix, ["English", "Dutch", "German"])
    assert calls and index.get_state(ix, "languages") == ["Dutch", "English", "German"]


def test_browse_filters(ix):  # noqa: F811
    index.upsert(ix, [doc("a", "The Zebra 1 1990", language="eng"), doc("b", "Élan 2 1990", language="dut"),
                      doc("c", "64'er 3 1990"), doc("d", "Chip 4 1990", language="ger"),
                      doc("p", "Playboy 5 1990", language="eng", collection=["sfmagazines"]),
                      doc("e", "Tech Gian 6", collection=["videogamemagazines", "adultgamemagazines"])], 1)
    index.set_state(ix, updated_at=1.0)
    ix.commit()
    browse.rebuild()

    def names(**kw):
        return [m["name"] for m in browse.magazines(BOTH, few=True, sort="name", **kw)[0]]
    assert names() == ["Chip", "Élan", "Playboy", "Tech Gian", "The Zebra", "64'er"]
    assert names(languages=["English", "Dutch"], adult=False) == ["Élan", "The Zebra", "64'er"]
    assert [names(letter=x) for x in ("e", "z", "0-9", "other")] == [["Élan"], ["The Zebra"], ["64'er"], []]
    assert "Adult" in [g["name"] for g in browse.genres(BOTH, few=True)]
    assert "Adult" not in [g["name"] for g in browse.genres(BOTH, few=True, adult=False)]


def test_pages(con, listed, monkeypatch):  # noqa: F811
    TestClient = pytest.importorskip("fastapi.testclient").TestClient
    monkeypatch.setenv("MAGINDEX_NO_RUNNER", "1")
    from magindex import app
    monkeypatch.setattr(app, "con", lambda: con)
    c = TestClient(app.app)
    page = c.get("/browse").text
    assert "All magazines A–Z" in page and 'name="on" value="1" checked' in page
    page = c.get("/browse?all=1&sort=name&few=1").text
    assert "/browse/title/edge" in page and "/browse/title/kijk" in page and "<b>All</b>" in page
    assert "/browse/title/edge" not in c.get("/browse?letter=k&few=1").text
    c.post("/browse/adult", data={})
    assert 'name="on" value="1" checked' not in c.get("/browse").text and db.get_setting(con, "adult") is False
    c.post("/browse/adult", data={"on": 1})
    assert db.get_setting(con, "adult") is True
    assert 'name="auto_delete" value="1" checked' in c.get("/settings").text
    c.post("/settings/languages", data={"language": ["German", "Klingon"]})
    assert languages.enabled(con) == ["English", "Dutch", "German"] and not languages.auto_delete(con)
    assert "<option >German</option>" in c.get("/browse").text and "German" in c.get("/find?q=edge").text
    assert find.language_options(con)[""] == "English + Dutch + German"
    assert c.post("/settings/languages", headers={"origin": "http://evil.example"}).status_code == 403
