from magindex import db, download, jobs, ocr


def setup(tmp_path, monkeypatch, n=2):
    monkeypatch.setattr(db, "DATA_DIR", tmp_path)
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "t.sqlite")
    db.init()
    con = db.connect()
    con.execute("INSERT INTO series (library_id, name) VALUES (1, 'EDGE')")
    for i in range(1, n + 1):
        con.execute("INSERT INTO item (library_id, series_id, relpath, title, size, mtime, phash)"
                    " VALUES (1, 1, ?, ?, 1, 0, 'x')", (f"{i}.pdf", f"EDGE {i}"))
    con.commit()
    return con


def test_enqueue_dedupes_and_positions(tmp_path, monkeypatch):
    con = setup(tmp_path, monkeypatch)
    assert jobs.enqueue(con, [1, 2], "ocr") == 2
    assert jobs.enqueue(con, [1, 2], "ocr") == 0
    assert jobs.pending(con, 2)["ocr"]["position"] == 2
    assert jobs.cancel(con, jobs.pending(con, 1)["ocr"]["id"])
    assert jobs.pending(con, 2)["ocr"]["position"] == 1
    assert jobs.enqueue(con, [1], "ocr") == 1  # cancelled jobs don't block a new one


def test_ocr_runner_one_at_a_time(tmp_path, monkeypatch):
    con = setup(tmp_path, monkeypatch)
    ran = []
    monkeypatch.setattr(ocr, "run", lambda i, force=False: ran.append(i) or (_ for _ in ()).throw(RuntimeError("x"))
                        if i == 2 else ran.append(i))
    jobs.enqueue(con, [1, 2], "ocr")
    assert jobs.run_next_ocr(con) and ran == [1]
    assert jobs.run_next_ocr(con) and ran == [1, 2]
    assert not jobs.run_next_ocr(con)
    st = {r["item_id"]: (r["status"], r["error"]) for r in con.execute("SELECT * FROM job")}
    assert st == {1: ("done", None), 2: ("error", "x")}


def test_summary_waits_for_ocr(tmp_path, monkeypatch):
    con = setup(tmp_path, monkeypatch)
    jobs.enqueue(con, [1, 2], "ocr")
    jobs.enqueue(con, [1, 2], "summary")
    assert jobs.claim_summary(con) is None  # no OCR done yet
    con.execute("INSERT INTO item_ocr (item_id, status) VALUES (2, 'done')")
    con.commit()
    assert jobs.claim_summary(con) is None  # item 2 still has a queued OCR job
    con.execute("UPDATE job SET status='done' WHERE kind='ocr' AND item_id=2")
    con.commit()
    job = jobs.claim_summary(con)
    assert job["item_id"] == 2 and jobs.claim_summary(con) is None
    jobs.summary_done(con, 2)
    assert "summary" not in jobs.pending(con, 2)
    # item 1: OCR fails -> its summary job is failed, not left queued forever
    con.execute("UPDATE job SET status='error' WHERE kind='ocr' AND item_id=1")
    con.execute("INSERT INTO item_ocr (item_id, status) VALUES (1, 'error')")
    con.commit()
    jobs.fail_orphan_summaries(con)
    assert con.execute("SELECT status FROM job WHERE kind='summary' AND item_id=1").fetchone()[0] == "error"


def test_restart_requeues_running_ocr(tmp_path, monkeypatch):
    con = setup(tmp_path, monkeypatch)
    jobs.enqueue(con, [1], "ocr")
    jobs.claim_ocr(con)
    monkeypatch.setattr(jobs, "_loop", lambda: None)
    monkeypatch.setattr(jobs, "_runner", None)
    jobs.start_runner()
    assert con.execute("SELECT status FROM job").fetchone()[0] == "queued"


def test_overview(tmp_path, monkeypatch):
    con = setup(tmp_path, monkeypatch)
    jobs.enqueue(con, [1, 2], "ocr")
    jobs.claim_ocr(con)
    ocr_view = jobs.overview(con)["ocr"]
    assert [r["name"] for r in ocr_view["running"]] == ["EDGE"]
    assert (ocr_view["queued"], ocr_view["done_today"], ocr_view["eta_minutes"]) == (1, 0, None)


def test_remaining(tmp_path, monkeypatch):
    con = setup(tmp_path, monkeypatch, 6)
    con.execute("UPDATE item SET missing=1 WHERE id=6")
    con.executemany("INSERT INTO item_ocr (item_id, status, chars) VALUES (?,?,?)",
                    [(1, "done", 50), (2, "done", 50), (3, "done", 0), (4, "error", None), (6, "done", 50)])
    con.execute("INSERT INTO item_summary (item_id, data) VALUES (1, '{}')")
    con.commit()
    # 3 has no text to summarise, 4 failed and 5 was never read; 6 is gone from the disk
    assert jobs.remaining(con) == {"total": 5, "ocr_done": 3, "ocr_left": 2, "summary_done": 1,
                                   "summary_left": 3, "summary_ready": 1}


def test_finished_jobs_leave_the_list(tmp_path, monkeypatch):
    con = setup(tmp_path, monkeypatch, 7)
    for i, (status, ago) in enumerate([("done", "-2 hours"), ("done", "-2 days"), ("cancelled", "-2 days"),
                                       ("error", "-2 days"), ("error", "-8 days"), ("queued", None),
                                       ("held", None)], 1):
        con.execute("INSERT INTO job (item_id, kind, status, created_at, finished_at)"
                    " VALUES (?, 'ocr', ?, datetime('now', '-30 days'), datetime('now', ?))", (i, status, ago))
    assert {r["item_id"] for r in jobs.listing(con)} == {1, 4, 5, 6, 7}
    [old] = [r["id"] for r in jobs.listing(con) if r["item_id"] == 5]
    assert jobs.retry(con, old) and not jobs.retry(con, old)
    assert [r["status"] for r in jobs.listing(con) if r["item_id"] == 5] == ["queued"]
    con.execute("DELETE FROM job WHERE item_id=5 AND status='queued'")
    assert download.remove_failed(con, "job") == 1
    assert {r["item_id"] for r in jobs.listing(con)} == {1, 6, 7}
    assert con.execute("SELECT COUNT(*) FROM job").fetchone()[0] == 7


def test_retry_summary_queues_failed_ocr(tmp_path, monkeypatch):
    con = setup(tmp_path, monkeypatch)
    con.execute("INSERT INTO item_ocr (item_id, status) VALUES (1, 'error')")
    jobs.enqueue(con, [1], "summary")
    jobs.fail_orphan_summaries(con)
    [row] = jobs.listing(con)
    assert row["status"] == "error" and jobs.retry(con, row["id"])
    jobs.fail_orphan_summaries(con)
    assert {(r["kind"], r["status"]) for r in jobs.listing(con)} == {("ocr", "queued"), ("summary", "queued")}
