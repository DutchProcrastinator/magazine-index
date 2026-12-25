# Handoff

## Completed (2026-12-25)
- Search for missing issues on request: button on `/gaps` (all magazines, or ↻ for one) and on `/available/{id}`. archive.org is asked live, the smaller sites from their stored listings. Deployed by hand 2026-12-25 (code only; docs and tests on LXC 305 lag). Files: `magindex/sources/gapsearch.py`, `static/gapsearch.js`, `tests/test_sources.py`.
- Reading progress can be reset: ✕ on the covers of "Continue reading" (front page, `/reading`), "Reset progress" on the issue page. The front page was tested live, not on a touch screen. Files: `_reading_card.html`, `item.html`, `style.css`, `tests/test_reading.py`.

## Current State
- `main`: 319 tests pass, all pushed, nothing uncommitted. The three app files were copied to LXC 305 by hand (auto mode blocks `rsync --delete` in `deploy.sh` unless the user asks for it); docs and tests there lag until the next deploy.
- `/jobs` lists the scheduled jobs with next and last run and a log per run (`magindex/schedule.py`), deployed by hand 2026-12-25. Once `magazine-ocr-import` has ended and its log no longer matters, its name can go from `schedule.JOBS`.
- **OCR text import** (`magazine-ocr-import` on LXC 305, transient, started 10:27, 3,754 archive.org items), active at 11:54, 319 issues imported. Pauses 03:00–06:00; started again after a stop or reboot, it goes on where it was.
  - Log: `journalctl -u magazine-ocr-import`; count `: N pages from` (imported) and `: failed: `. `[n/3754]` counts uploads, not issues.
  - 2 failures: Electronic Games #2 (DNS hiccup) and CD-ROM Today #4 (item 1061, Tesseract hung on `raw/1061/00027.jpg`, may do so again). "Other text here", "no text there" and "too little text" are skips: those need Tesseract.
  - Every night from 2026-12-26: `magazine-source-ocr.service`, started by `magazine-source-index.service` when that is done (02:00-02:30; log on `/jobs`). Not seen running yet. The transient run still uses the older code.
- **Grok summary run**, started 10:41, active at 11:54. The user wants it to go on until 75% of Grok's weekly limit: at most 900 issues, EDGE first, then whatever has text and no summary.
  - Units: `magazine-grok-run` on 192.168.0.42 (`SUMMARY_MAX=834`, set at 11:44 with 66 done) and `magazine-summary-feed` on LXC 305 (`scripts/feed_summaries.py`). Stop: `systemctl stop` on both. A reboot ends them: lower the cap by what was done.
  - Weekly limit, read by the user (the CLI doesn't show it): 4% after 51 issues, 6% after 79, 31% after 383 (16:28), so about 12.4 issues per percent. The cap (900 plus 14 before the run) lands at about 74%, around 00:45; no need to change it. Enough issues have text: 442 were waiting at 16:28.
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
