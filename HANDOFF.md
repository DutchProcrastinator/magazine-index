# Handoff

## Completed (2026-12-26)
- Series addresses use the name (`/series/edge`), old numbers redirect: `magindex/slugs.py`, `series_url` and `series_ref` in `app.py`. Copied to LXC 305 by hand and checked there.

## Completed (2026-12-25)
- 12 review findings fixed, see `TASKS.md` (Maintenance) and `DECISIONS.md`; new `tests/test_app.py` for the protection of the routes. `summary_next_old` in `app.py` (claim by GET) can go: the worker that needed it has ended.
- "Download missing (N)" on the magazine pages (`/series/{id}`): queues the best copy of every issue that can be downloaded, after a confirmation with the size, then goes to `/jobs`. Leaves out look-only sites (RetroMags) and what was deleted or downloaded before. Files: `magindex/app.py` (`/gaps/download`, `what=all` with `series`), `series.html`, `tests/test_sources.py`.
- The downloader takes over archive.org's OCR text right after filing an issue (`download.take_text`, `ocr_text.take_one`). Seen working live: PC Gamer UK #58, 184 pages, 14 s. Files copied to LXC 305 by hand.

## Current State
- `main`: 359 tests pass, all pushed, nothing uncommitted. App files were copied to LXC 305 by hand (auto mode blocks `rsync --delete` in `deploy.sh` unless the user asks for it); docs and tests there lag until the next deploy.
- The bulk download buttons (`/gaps`, `/available/{id}`, `/series/{id}`) were tested live only up to the confirmation: no real bulk download has been queued yet.
- `/jobs` lists the scheduled jobs with next and last run and a log per run (`magindex/schedule.py`), deployed by hand 2026-12-25. `magazine-ocr-import` has ended: its name can go from `schedule.JOBS` once its log no longer matters.
- **OCR text import** finished 2026-12-25 21:38 (3,754 archive.org items): 1,410 issues imported, 212 not usable (need Tesseract), 57 failed: 54 HTTP 500 at archive.org, 2 DNS, 1 Tesseract hang (CD-ROM Today #4, item 1061).
  - From 2026-12-26 `magazine-source-ocr.service` runs every night, started by `magazine-source-index.service` (02:00-02:30; log on `/jobs`), and should retry the failures. No full run seen yet; its "failed" state on 2026-12-25 is only a run stopped after 3 s.
- **Grok summary run** (2026-12-25 10:41 to 2026-12-26 07:00): 1,160 issues, no failures, then Cursor's weekly limit ("ActionRequiredError: Weekly usage limit reached"); the worker stopped by itself. About 370 issues with text have no summary yet.
  - **Goes on by itself on 2027-01-01** (limit resets 10:15, says the user): `magazine-grok-feed.timer` on LXC 305 (10:18, fills the queue) and `magazine-grok-run.timer` on 192.168.0.42 (10:20). Both stop by themselves when every issue with text has a summary; the worker also stops at the limit. Cancel: `systemctl disable --now` on both timers. If the worker stops at the limit, the feeder keeps running with up to 5 jobs waiting.
  - The feeder started by hand (`magazine-summary-feed`) is still on with 5 jobs waiting; the new one takes over from it.
  - Quality, checked against the OCR text (1,175 Grok summaries): 0.3% of titles not found in the issue, nearly all scores are in the text, but only 80% of titles are on the page given (Claude 96%, agy 92%, codex 86%). In 154 issues under half are right; in the two looked at, Grok gave the printed page number instead of the scan's. The prompt now forbids that, not tried on Grok yet (limit).
- **EDGE:** 58 issues had OCR but no summary (mostly done by the Grok run); 60 more (#125, July 2003, and later) need both. Item IDs: `/tmp/claude-run-ids` on LXC 305 (lost at a reboot).
- `magazine-summary` on 192.168.0.42 is off: don't re-enable it or start bulk summary runs without asking. codex is out until 2027-01-13, so `magazine-vision` backs off until then. The 93 `error` jobs are old attempts; those issues have a summary.
- Not tried yet: adding a language in the settings (full crawl the night after).
- Not checked: whether the 2026-12-23 Drive backup renamed the moved guides instead of uploading them again (log on the Proxmox host, ask first), and the downloader's pause 03:00–06:00.
- Old DB copies on LXC 305, to delete once all looks right: `magindex.before-review.sqlite`, `magindex.before-idfix.sqlite` in `/var/lib/magazine-index`.
- PU #58/#59 are right in the metadata, but the files are still named the wrong way round (`058.PDF` is #59).
- World Radio History: 454 of 85,260 issues have no year. After changing `wrh_name`, run `scripts/wrh_rename.py --apply` on LXC 305 instead of crawling again. 4,878 fanac.org issues have no language label.

## Next Step
1. After 2027-01-01: check the Grok run (`journalctl -u magazine-grok-run` on 192.168.0.42) and whether the page numbers are right now. Then remove the four `magazine-grok-*` units (hosts and `deploy/`) and `summary_next_old`. Files: `worker/summarize.py`, `scripts/feed_summaries.py`.
2. Check the log of the first nightly OCR text run (2026-12-26): did the 57 failures go through? File: `magindex/sources/ocr_text.py`.
3. On or after 2026-12-26, check the first weekly catalog run (`journalctl -u magazine-source-catalog`). Files: `magindex/sources/catalog.py`, `sites.py`.
4. For the user: choose on `/duplicates` (16 issues), pick between the 2 guide duplicates (`TASKS.md`), try OPDS in a reader app.
