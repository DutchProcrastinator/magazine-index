"""Keep a few summary jobs queued, for a one-off run that also takes issues whose text is still coming in.

Usage (on the app host, as magindex, with MAGINDEX_DATA set and PYTHONPATH=/opt/magazine-index):
  python feed_summaries.py MAX [--until-done] [SERIES ...]
Queues issues with stored text and no summary, those of the named series first, and stops after MAX.
Each issue is queued at most once per run, so a cancelled or failed one isn't tried again. Start the worker
with the same SUMMARY_MAX. With --until-done it also stops once no issue is left to queue and no summary job
is waiting or running."""
import sys
import time

from magindex import db, jobs

DEPTH = 5    # jobs kept waiting
PAUSE = 60   # seconds between looks


def candidates(con, first=(), skip=()):
    rows = con.execute("""SELECT i.id, s.name FROM item i JOIN item_ocr o ON o.item_id=i.id AND o.status='done'
        LEFT JOIN series s ON s.id=i.series_id JOIN library l ON l.id=i.library_id AND l.kind='magazines'
        WHERE i.missing=0 AND COALESCE(o.chars, 1) > 0
          AND NOT EXISTS (SELECT 1 FROM item_summary z WHERE z.item_id=i.id)
          AND NOT EXISTS (SELECT 1 FROM job j WHERE j.item_id=i.id AND j.status IN ('queued','running'))
        ORDER BY s.name, i.year, i.month, i.id""").fetchall()
    rows = [r for r in rows if r["id"] not in skip]
    rank = {name: n for n, name in enumerate(first)}
    return [r["id"] for r in sorted(rows, key=lambda r: rank.get(r["name"], len(rank)))]


def feed(con, limit, first, seen):
    """One look: tops the queue up to DEPTH without going over `limit` issues in total."""
    waiting = con.execute("SELECT COUNT(*) FROM job WHERE kind='summary' AND status='queued'").fetchone()[0]
    ids = candidates(con, first, seen)[:max(0, min(DEPTH - waiting, limit - len(seen)))]
    jobs.enqueue(con, ids, "summary")
    seen.update(ids)
    return ids


def done(con, seen):
    """Nothing left to queue, and no summary job waiting or running."""
    return not candidates(con, skip=seen) and not con.execute(
        "SELECT 1 FROM job WHERE kind='summary' AND status IN ('queued','running')").fetchone()


def main(argv):
    until_done = "--until-done" in argv
    argv = [a for a in argv if a != "--until-done"]
    if not argv or not argv[0].isdigit():
        sys.exit(__doc__)
    limit, seen = int(argv[0]), set()
    con = db.connect()
    while len(seen) < limit:
        ids = feed(con, limit, argv[1:], seen)
        if ids:
            print(f"queued {ids} ({len(seen)}/{limit})", flush=True)
        elif until_done and done(con, seen):
            print("nothing left, stopping", flush=True)
            return
        time.sleep(PAUSE)


if __name__ == "__main__":
    main(sys.argv[1:])
