from magindex import db, ocr


def test_clean_drops_noise_lines():
    assert ocr.clean("Hello world\n|| — ~ .\n= :\nDoom II\n\n\n\nEnd") == "Hello world\n\nDoom II\n\nEnd"


def test_fts_search_and_reocr(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATA_DIR", tmp_path)
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "t.sqlite")
    db.init()
    con = db.connect()
    lib = con.execute("SELECT id FROM library LIMIT 1").fetchone()[0]
    con.execute("INSERT INTO series (library_id, name) VALUES (?, 'EDGE')", (lib,))
    con.execute("INSERT INTO item (library_id, series_id, relpath, title, size, mtime, phash)"
                " VALUES (?, 1, 'a.pdf', 'EDGE 6', 1, 0, 'x')", (lib,))
    con.execute("INSERT INTO page_text (item_id, page, text) VALUES (1, 4, 'Review: Doom on the Jaguar')")
    con.commit()
    assert [(r["item_id"], r["page"]) for r in ocr.search(con, "jaguar doom")] == [(1, 4)]
    ocr.search(con, 'doom "unbalanced')  # bad FTS syntax falls back instead of raising
    con.execute("DELETE FROM page_text WHERE item_id=1")
    con.commit()
    assert ocr.search(con, "jaguar") == []
    assert ocr.full_text(con, 1) == ""


def test_lang_for_dutch_series(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATA_DIR", tmp_path)
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "t.sqlite")
    db.init()
    con = db.connect()
    con.execute("INSERT INTO series (library_id, name, language) VALUES (1, 'Power Unlimited', 'Dutch')")
    con.execute("INSERT INTO series (library_id, name, language) VALUES (1, 'EDGE', 'English')")
    assert ocr.lang_for(con, {"series_id": 1}) == "nld+eng"
    assert ocr.lang_for(con, {"series_id": 2}) == "eng"


def test_clean_rejoins_hyphenated_words():
    assert ocr.clean("Probe Entertain-\nment langs\nom te be-\nkijken. PC-\nGames") == \
        "Probe Entertainment\nlangs\nom te bekijken.\nPC-\nGames"
