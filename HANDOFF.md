# Handoff

## Completed (2026-12-25)
- "Download missing (N)" on the magazine pages (`/series/{id}`): queues the best copy of every issue that can be downloaded, after a confirmation with the size. Deployed by hand; the button was tested live up to the confirmation, nothing was queued. Files: `series.html`, `/gaps/download` in `app.py` (`what=all` with `series`).
- Wrong matches among the missing issues fixed: "Download all available" went from 5,359 to 4,102. Offers from years outside a series' `run`, from another country or with a word of `series.not_names` go to "couldn't be matched"; offers of a magazine with its own series are left out there; volume and running numbers of one issue are merged. `run` was filled in for 14 magazines with a namesake (from general knowledge, not looked up), `not_names` for Analog, PSX and RETRO. Deployed by hand. Files: `magindex/sources/__init__.py` (`compare`, `_namesake`, `_merge_numberings`), `db.py`, `series.html`, `available.html`.
- Download all that was found: "Download all N" after a search (`/gaps`, `/available/{id}`), "Download all available" on `/gaps` (2.8 TB free), "Cancel all queued" on `/jobs`. Deployed by hand 2026-12-25. The buttons were not pressed on the live app (tests only), so nothing was queued. Files: `download.takeable`, `gapsearch.found`, `/gaps/download` in `app.py`, `static/gapsearch.js`.
- Search for missing issues on request: button on `/gaps` (all magazines, or ↻ for one) and on `/available/{id}`. archive.org is asked live, the smaller sites from their stored listings. Deployed by hand 2026-12-25 (code only; docs and tests on LXC 305 lag). Files: `magindex/sources/gapsearch.py`, `static/gapsearch.js`, `tests/test_sources.py`.
- Reading progress can be reset: ✕ on the covers of "Continue reading" (front page, `/reading`), "Reset progress" on the issue page. The front page was tested live, not on a touch screen. Files: `_reading_card.html`, `item.html`, `style.css`, `tests/test_reading.py`.

## Current State
- `main`: 330 tests pass, all pushed, nothing uncommitted. The three app files were copied to LXC 305 by hand (auto mode blocks `rsync --delete` in `deploy.sh` unless the user asks for it); docs and tests there lag until the next deploy.
- `/jobs` lists the scheduled jobs with next and last run and a log per run (`magindex/schedule.py`), deployed by hand 2026-12-25. Once `magazine-ocr-import` has ended and its log no longer matters, its name can go from `schedule.JOBS`.
- **OCR text import** (`magazine-ocr-import` on LXC 305, transient, started 10:27, 3,754 archive.org items), active at 11:54, 319 issues imported. Pauses 03:00–06:00; started again after a stop or reboot, it goes on where it was.
  - Log: `journalctl -u magazine-ocr-import`; count `: N pages from` (imported) and `: failed: `. `[n/3754]` counts uploads, not issues.
  - 2 failures: Electronic Games #2 (DNS hiccup) and CD-ROM Today #4 (item 1061, Tesseract hung on `raw/1061/00027.jpg`, may do so again). "Other text here", "no text there" and "too little text" are skips: those need Tesseract.
  - Every night from 2026-12-26: `magazine-source-ocr.service`, started by `magazine-source-index.service` when that is done (02:00-02:30; log on `/jobs`). Not seen running yet. The transient run still uses the older code.
- **Grok summary run**, started 10:41, no cap since 16:31 (user: push it to Grok's weekly limit): EDGE first, then whatever has text and no summary.
  - Units: `magazine-grok-run` on 192.168.0.42 (`SUMMARY_MAX=0`, `SUMMARY_BACKOFF=900`) and `magazine-summary-feed` on LXC 305 (`scripts/feed_summaries.py`, limit 100000). The worker stops by itself after 3 failures in a row of any kind (`SUMMARY_STOP_AFTER=3`), so at the limit; what Cursor says there hasn't been seen yet. The feeder doesn't stop by itself: stop it then, and cancel the 5 or so jobs left in the queue. Stop: `systemctl stop` on both. A reboot ends them.
  - Weekly limit, read by the user (the CLI doesn't show it): 4% after 51 issues, 6% after 79, 31% after 383 (16:28), so about 12.4 issues per percent. 100% would be about 1,235 issues, around 06:00 on 2026-12-26. 442 issues with text were waiting at 16:28 and the archive.org import adds more; if they run out, the worker waits for new ones.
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
2. When the OCR import has ended, tick it in `TASKS.md`; the first nightly run (2026-12-26) retries the failures: check its log. File: `magindex/sources/ocr_text.py`.
3. On or after 2026-12-26, check the first weekly catalog run (`journalctl -u magazine-source-catalog`). Files: `magindex/sources/catalog.py`, `sites.py`.
4. For the user: choose on `/duplicates` (16 issues), pick between the 2 guide duplicates (`TASKS.md`), try OPDS in a reader app.
