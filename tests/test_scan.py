from magindex.scan import walk


def test_walk_skips_gamefaqs(tmp_path):
    for rel in ["A/Mag Issue 1.cbz", "Gamespot_Gamefaqs_TXTs/x.7z", "B/FF9 - GameFAQs.zip", "C/notes.txt"]:
        f = tmp_path / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(b"x")
    assert [rel for _, rel in walk(str(tmp_path))] == ["A/Mag Issue 1.cbz"]
