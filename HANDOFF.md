# Handoff

## Completed (2026-12-25)
- 12 review findings fixed, see `TASKS.md` (Maintenance) and `DECISIONS.md`; new `tests/test_app.py` for the protection of the routes. The running Grok worker still claims jobs with GET: `summary_next_old` in `app.py` lets it, remove that after the run.
- "Download missing (N)" on the magazine pages (`/series/{id}`): queues the best copy of every issue that can be downloaded, after a confirmation with the size, then goes to `/jobs`. Leaves out look-only sites (RetroMags) and what was deleted or downloaded before. Files: `magindex/app.py` (`/gaps/download`, `what=all` with `series`), `series.html`, `tests/test_sources.py`.
- The downloader takes over archive.org's OCR text right after filing an issue (`download.take_text`, `ocr_text.take_one`). Seen working live: PC Gamer UK #58, 184 pages, 14 s. Files copied to LXC 305 by hand.

## Current State
- `main`: 355 tests pass, all pushed, nothing uncommitted. App files were copied to LXC 305 by hand (auto mode blocks `rsync --delete` in `deploy.sh` unless the user asks for it); docs and tests there lag until the next deploy.
- The bulk download buttons (`/gaps`, `/available/{id}`, `/series/{id}`) were tested live only up to the confirmation: no real bulk download has been queued yet.
- `/jobs` lists the scheduled jobs with next and last run and a log per run (`magindex/schedule.py`), deployed by hand 2026-12-25. `magazine-ocr-import` has ended: its name can go from `schedule.JOBS` once its log no longer matters.
- **OCR text import** finished 2026-12-25 21:38 (3,754 archive.org items): 1,410 issues imported, 212 not usable (need Tesseract), 57 failed: 54 HTTP 500 at archive.org, 2 DNS, 1 Tesseract hang (CD-ROM Today #4, item 1061).
  - From 2026-12-26 `magazine-source-ocr.service` runs every night, started by `magazine-source-index.service` (02:00-02:30; log on `/jobs`), and should retry the failures. No full run seen yet; its "failed" state on 2026-12-25 is only a run stopped after 3 s.
- **Grok summary run**, started 10:41, still active at 22:46, no cap since 16:31 (user: push it to Grok's weekly limit): EDGE first, then whatever has text and no summary.
  - Units: `magazine-grok-run` on 192.168.0.42 (`SUMMARY_MAX=0`, `SUMMARY_BACKOFF=900`) and `magazine-summary-feed` on LXC 305 (`scripts/feed_summaries.py`, limit 100000). The worker stops by itself after 3 failures in a row of any kind (`SUMMARY_STOP_AFTER=3`), so at the limit; what Cursor says there hasn't been seen yet. The feeder doesn't stop by itself: stop it then, and cancel the 5 or so jobs left in the queue. Stop: `systemctl stop` on both. A reboot ends them.
  - Weekly limit, read by the user (the CLI doesn't show it): 4% after 51 issues, 6% after 79, 31% after 383 (16:28), so about 12.4 issues per percent. 100% would be about 1,235 issues, around 06:00 on 2026-12-26. At 21:42, 828 issues with text had no summary; if they run out, the worker waits for new ones.
  - `grok-4.7-medium`: 60–100 s per issue; low effort was no faster or cheaper.
- **EDGE:** 58 issues had OCR but no summary (the Grok run is doing those); 60 more (#125, July 2003, and later) need both. Item IDs: `/tmp/claude-run-ids` on LXC 305 (lost at a reboot).
- `magazine-summary` on 192.168.0.42 is off: don't re-enable it or start bulk summary runs without asking. codex is out until 2027-01-13, so `magazine-vision` backs off until then. The 93 `error` jobs are old attempts; those issues have a summary.
- Not tried yet: adding a language in the settings (full crawl the night after).
- Not checked: whether the 2026-12-23 Drive backup renamed the moved guides instead of uploading them again (log on the Proxmox host, ask first), and the downloader's pause 03:00–06:00.
- Old DB copies on LXC 305, to delete once all looks right: `magindex.before-review.sqlite`, `magindex.before-idfix.sqlite` in `/var/lib/magazine-index`.
- PU #58/#59 are right in the metadata, but the files are still named the wrong way round (`058.PDF` is #59).
- World Radio History: 454 of 85,260 issues have no year. After changing `wrh_name`, run `scripts/wrh_rename.py --apply` on LXC 305 instead of crawling again. 4,878 fanac.org issues have no language label.

## Next Step
1. Check the Grok run and ask the user for the percentage; cancel what is left in the queue when it ends. Files: `worker/summarize.py`, `scripts/feed_summaries.py`.
2. Check the log of the first nightly OCR text run (2026-12-26): did the 57 failures go through? File: `magindex/sources/ocr_text.py`.
3. On or after 2026-12-26, check the first weekly catalog run (`journalctl -u magazine-source-catalog`). Files: `magindex/sources/catalog.py`, `sites.py`.
4. For the user: choose on `/duplicates` (16 issues), pick between the 2 guide duplicates (`TASKS.md`), try OPDS in a reader app.
