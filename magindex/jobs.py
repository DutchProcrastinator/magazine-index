"""Job queue for OCR and summaries (table `job`).

OCR jobs run in the app, one at a time, in a single background thread (`start_runner`), so
several issues can be queued without OCR runs competing for the disk and CPU.
Summary jobs are claimed by worker/summarize.py --queue on the small scripts host (where the LLM
logins live) through /api/jobs/summary/next; a summary job waits until the item's OCR is done.
"""
import sys
import threading
import time

from . import db, download, ocr

KINDS = ("ocr", "summary")
IDLE_SLEEP = 5
STALE_SUMMARY = "-2 hours"  # a claimed summary job without a result after this is queued again

_runner = None


def enqueue(con, item_ids, kind, force=False) -> int:
    """Queue `kind` for each item unless it already has a queued/running job of that kind.
    Returns the number of new jobs."""
    if kind not in KINDS:
        raise ValueError(kind)
    n = 0
    for i in item_ids:
        if con.execute("SELECT 1 FROM job WHERE item_id=? AND kind=? AND status IN ('queued','running')",
                       (i, kind)).fetchone():
            continue
        con.execute("INSERT INTO job (item_id, kind, force) VALUES (?,?,?)", (i, kind, int(bool(force))))
        n += 1
    con.commit()
    return n


def cancel(con, job_id) -> bool:
    """Cancel a queued job (running OCR jobs finish their current item)."""
    cur = con.execute("UPDATE job SET status='cancelled', finished_at=datetime('now')"
                      " WHERE id=? AND status='queued'", (job_id,))
    con.commit()
    return cur.rowcount > 0


def retry(con, job_id) -> bool:
    """Queue a failed job again; a summary whose OCR failed gets that queued too. Off the list without a new job when
    the issue already has one waiting."""
    job = con.execute("SELECT * FROM job WHERE id=? AND status='error'", (job_id,)).fetchone()
    if not job:
        return False
    if job["kind"] == "summary" and con.execute("SELECT 1 FROM item_ocr WHERE item_id=? AND status='error'",
                                                (job["item_id"],)).fetchone():
        enqueue(con, [job["item_id"]], "ocr")
    enqueue(con, [job["item_id"]], job["kind"], job["force"])
    download.remove_failed(con, "job", job_id)
    return True


def pending(con, item_id) -> dict:
    """{kind: job row} of queued/running jobs for one item, with queue position for queued ones."""
    out = {}
    for r in con.execute("SELECT * FROM job WHERE item_id=? AND status IN ('queued','running')", (item_id,)):
        d = dict(r)
        if d["status"] == "queued":
            d["position"] = con.execute("SELECT COUNT(*) FROM job WHERE kind=? AND status='queued' AND id<=?",
                                        (d["kind"], d["id"])).fetchone()[0]
        out[d["kind"]] = d
    return out


def finish(con, job_id, error=None):
    con.execute("UPDATE job SET status=?, error=?, finished_at=datetime('now') WHERE id=?",
                ("error" if error else "done", str(error)[:500] if error else None, job_id))
    con.commit()


def claim_ocr(con):
    row = con.execute("SELECT * FROM job WHERE kind='ocr' AND status='queued' ORDER BY id LIMIT 1").fetchone()
    if not row:
        return None
    cur = con.execute("UPDATE job SET status='running', started_at=datetime('now') WHERE id=? AND status='queued'",
                      (row["id"],))
    con.commit()
    return row if cur.rowcount else None


def run_next_ocr(con) -> bool:
    """Run the oldest queued OCR job; False when the queue is empty."""
    job = claim_ocr(con)
    if not job:
        return False
    try:
        ocr.run(job["item_id"], bool(job["force"]))
        finish(con, job["id"])
    except Exception as e:  # noqa: BLE001 - stored on the job and in item_ocr
        print(f"OCR job {job['id']} (item {job['item_id']}) failed: {e}", file=sys.stderr)
        finish(con, job["id"], e)
    finally:
        ocr._running.pop(job["item_id"], None)
    return True


def _loop():
    con = db.connect()
    while True:
        try:
            if not run_next_ocr(con):
                time.sleep(IDLE_SLEEP)
        except Exception as e:  # noqa: BLE001 - keep the runner alive
            print(f"OCR runner: {e}", file=sys.stderr)
            time.sleep(30)


def start_runner():
    """Start the OCR runner thread (once per process). OCR jobs left 'running' by a restart are re-queued."""
    global _runner
    if _runner:
        return
    con = db.connect()
    con.execute("UPDATE job SET status='queued', started_at=NULL WHERE kind='ocr' AND status='running'")
    con.execute("UPDATE item_ocr SET status='error', error='interrupted (app restarted)' WHERE status='running'")
    con.commit()
    con.close()
    _runner = threading.Thread(target=_loop, daemon=True, name="ocr-runner")
    _runner.start()


def release(con, job_id):
    """A claimed job the worker couldn't do (no model answered) goes back in the queue."""
    con.execute("UPDATE job SET status='queued', started_at=NULL WHERE id=? AND status='running'", (job_id,))
    con.commit()


def requeue_stale(con):
    """Claimed summary jobs whose worker vanished without a result go back in the queue."""
    con.execute("UPDATE job SET status='queued', started_at=NULL WHERE kind='summary' AND status='running'"
                f" AND started_at < datetime('now', '{STALE_SUMMARY}')")
    con.commit()


def claim_summary(con):
    """Oldest queued summary job whose item has finished OCR and no pending OCR job."""
    requeue_stale(con)
    for row in con.execute("""
            SELECT j.* FROM job j JOIN item_ocr o ON o.item_id=j.item_id AND o.status='done'
            WHERE j.kind='summary' AND j.status='queued'
              AND NOT EXISTS (SELECT 1 FROM job k WHERE k.item_id=j.item_id AND k.kind='ocr'
                              AND k.status IN ('queued','running'))
            ORDER BY j.id""").fetchall():
        cur = con.execute("UPDATE job SET status='running', started_at=datetime('now') WHERE id=? AND status='queued'",
                          (row["id"],))
        con.commit()
        if cur.rowcount:
            return row
    con.commit()
    return None


def fail_orphan_summaries(con):
    """Summary jobs whose item's OCR failed (and isn't queued again) can never run: mark them failed."""
    con.execute("""UPDATE job SET status='error', error='OCR failed', finished_at=datetime('now')
        WHERE kind='summary' AND status='queued'
          AND item_id IN (SELECT item_id FROM item_ocr WHERE status='error')
          AND NOT EXISTS (SELECT 1 FROM job k WHERE k.item_id=job.item_id AND k.kind='ocr'
                          AND k.status IN ('queued','running'))""")
    con.commit()


def summary_done(con, item_id):
    con.execute("UPDATE job SET status='done', finished_at=datetime('now') WHERE item_id=? AND kind='summary'"
                " AND status IN ('queued','running')", (item_id,))
    con.commit()


def summary_failed(con, job_id, error):
    finish(con, job_id, error or "failed")


def overview(con) -> dict:
    """Per kind: running items, queue counts and a time estimate, for the live status in the UI."""
    requeue_stale(con)  # also when no worker is polling any more
    out = {}
    for kind in KINDS:
        running = [dict(r) for r in con.execute("""
            SELECT j.item_id, i.issue, i.date_label, s.name AS series, o.pages_done, o.page_count,
                   CAST(strftime('%s', 'now') - strftime('%s', j.started_at) AS INTEGER) AS seconds
            FROM job j JOIN item i ON i.id=j.item_id JOIN series s ON s.id=i.series_id
            LEFT JOIN item_ocr o ON o.item_id=j.item_id
            WHERE j.kind=? AND j.status='running' ORDER BY j.started_at, j.id""", (kind,))]
        for r in running:
            r["name"] = r.pop("series") + (f" #{r['issue']}" if r["issue"] else "")
        counts = dict(con.execute("""SELECT status, COUNT(*) FROM job WHERE kind=?
            AND (status IN ('queued','held') OR finished_at > datetime('now', '-1 day'))
            GROUP BY status""", (kind,)).fetchall())
        # pace over the jobs finished in the last half hour (several workers may run at once)
        n, span = con.execute("""SELECT COUNT(*), strftime('%s', 'now') - MIN(strftime('%s', finished_at))
            FROM job WHERE kind=? AND status='done' AND finished_at > datetime('now', '-30 minutes')""",
                              (kind,)).fetchone()
        left = counts.get("queued", 0) + len(running)
        eta = round(left * span / n / 60) if left and running and n >= 3 and span else None
        out[kind] = {"running": running, "queued": counts.get("queued", 0), "held": counts.get("held", 0),
                     "done_today": counts.get("done", 0), "failed_today": counts.get("error", 0),
                     "eta_minutes": eta}
    out["download"] = download.overview(con)
    return out


def remaining(con) -> dict:
    """How far the magazine libraries are, queued or not: issues with text and with a summary.
    `ready` = has text but no summary yet; `blank` = OCR found no text, so there is nothing to summarise."""
    total, text, summary, ready, blank = con.execute("""
        SELECT COUNT(*), COUNT(o.item_id), COUNT(z.item_id),
               COUNT(CASE WHEN z.item_id IS NULL AND COALESCE(o.chars, 1) > 0 THEN o.item_id END),
               COUNT(CASE WHEN z.item_id IS NULL AND o.chars = 0 THEN 1 END)
        FROM item i JOIN library l ON l.id=i.library_id AND l.kind='magazines'
        LEFT JOIN item_ocr o ON o.item_id=i.id AND o.status='done'
        LEFT JOIN item_summary z ON z.item_id=i.id
        WHERE i.missing=0""").fetchone()
    return {"total": total, "ocr_done": text, "ocr_left": total - text, "summary_done": summary,
            "summary_left": total - summary - blank, "summary_ready": ready}


def listing(con, limit=100):
    return con.execute(f"""
        SELECT j.*, datetime(j.created_at, 'localtime') AS created_local,
               datetime(j.finished_at, 'localtime') AS finished_local, i.title, i.issue, i.date_label, s.name AS series, o.pages_done, o.page_count
        FROM job j JOIN item i ON i.id=j.item_id JOIN series s ON s.id=i.series_id
        LEFT JOIN item_ocr o ON o.item_id=j.item_id
        WHERE {download.on_list('j')}
        ORDER BY j.status='running' DESC, j.status='queued' DESC, j.status='error' DESC,
                 CASE WHEN j.status='queued' THEN j.id END, j.finished_at DESC, j.id DESC
        LIMIT ?""", (limit,)).fetchall()
