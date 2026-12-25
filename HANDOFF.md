# Handoff

## Completed (2026-12-25)
- Reading progress can be reset: ✕ on the cards of "Continue reading" (front page, `/reading`) and "Reset progress" on the issue page; tested live.
- `/jobs` shows how many magazine issues still need OCR and a summary (`jobs.remaining()`; books not counted), worked out when the page loads.
- `/browse`: adult toggle and A–Z list. Settings: more languages, and auto-delete of issues in other languages (on). Live check of the 570 issues with text: none found. Not tried yet: adding a language for real (full crawl the night after).
- Deleting in the app (issue, selection, whole magazine) with `/trash`; tested live with a throwaway magazine. Works in all library folders since the permissions were fixed.
- Reading progress on the server with `/reading` (continue, up next, read later, finished) and marking in bulk.
- `/duplicates`: shows which pages one scan has and the other lacks. All 37 scans were read; 16 issues wait for a choice.
- EPUB reader; the 87 game books are indexed.
- `/review` is empty: 10 corrections, 327 wrong cover reads dismissed. inCite Video Gaming #9 moved to its own folder.
- Cleanup (only `HANDOFF.md` changed): old sources branch, its worktree and the crawl folders deleted, on the PC and on LXC 305. All its commits are on `main`.

- One-off EDGE run (night of 2026-12-25): 127 of 187 issues OCRed, 55 summarised (49 Claude, 6 agy), no failures; the takeover by agy worked. The rest was cancelled at the usage limits.
- Grok for summaries: `worker/summarize.py` sends it the text on stdin (`SUMMARY_ORDER=grok`), deployed. Used for EDGE #54-#67 (items 1664-1677), saved, no failures.
- Importer for archive.org's OCR text (`magindex/sources/ocr_text.py`), deployed. The full run was started 2026-12-25 10:27 as transient unit `magazine-ocr-import` on LXC 305 (3,754 archive.org items to look up). Log: `journalctl -u magazine-ocr-import`; stop: `systemctl stop magazine-ocr-import`. It pauses 03:00–06:00. A stopped run, or one ended by a reboot, goes on where it was when started again. At 11:42: 300 imported, 2 failed.
  - Status: count the log lines with `: N pages from` (imported) and `: failed: ` (failed); the last line it prints holds the totals. The `[n/3754]` counts archive.org uploads, not issues; ~950 issues is an estimate.
  - When it has ended: run it once more for the failures. Electronic Games #2 failed on a DNS hiccup. CD-ROM Today #4 (item 1061) failed because Tesseract hung on `raw/1061/00027.jpg` (300 s timeout) and may do so again. "Other text here" and "too little text" are skips, not failures: those issues need Tesseract.
  - Then tick the task in `TASKS.md`.

## Current State
- **EDGE, still to do:** 58 issues have OCR but no summary; 60 more (#125, July 2003, and later) need both. The Grok run below is working through the 58. Item IDs: `/tmp/claude-run-ids` on LXC 305 (lost at a reboot).
- Grok (Cursor `agent` CLI on 192.168.0.42, 2-week trial from 2026-12-25): `grok-4.7-medium` takes 60-100 s and about 76k input + 11k output tokens per issue. Low effort was no faster or cheaper. It lists more entries than Claude (80-90 against 45-60); titles and scores match the OCR text about as well. The CLI doesn't show the limit; the user reads it: 1% of the week after the first 4 issues, still 1% while the 13th was done, 4% after about 51 (2026-12-25 11:17), 6% after 79 (11:44): about 13 issues per percent, may lag.
- `main`: 305 tests passed at the last code change; everything deployed, committed and pushed.
- DB from before the review work: `/var/lib/magazine-index/magindex.before-review.sqlite` on LXC 305. Delete it, and the older `magindex.before-idfix.sqlite`, once everything looks right.
- PU #58 and #59 are corrected in the metadata; the files are still named `058.PDF` (is #59) and `059.PDF` (is #58).
- The new listings were read on the PC, so the catalog timer only re-reads each once it is older than its `Site.days`. 4,878 fanac.org issues have no language label.
- The 2026-12-23 03:00 Drive backup has to rename the moved guides (`--track-renames`), not upload them again. Not checked; the log is on the Proxmox host (ask first).
- First automatic runs still to be seen: weekly catalog timer (2026-12-26, `journalctl -u magazine-source-catalog`) and the downloader's pause 03:00–06:00.
- World Radio History: 454 of 85,260 issues have no year. After changing `wrh_name`, run `scripts/wrh_rename.py --apply` on LXC 305 instead of crawling again.
- `magazine-summary` on 192.168.0.42 is stopped and disabled: don't re-enable it or start bulk summary runs without asking. codex is out until 2027-01-13, so `magazine-vision` backs off until then. The 93 `error` jobs are old attempts; those issues have a summary.

- **Grok run, started 2026-12-25 10:41** (user: keep going until 75% of Grok's weekly limit; was 50%): at most 900 issues (raised from 550 at 11:44, after the 6% reading; 66 were done by then), EDGE first, then whatever has text and no summary (the archive.org import keeps adding). Two transient units: `magazine-grok-run` on 192.168.0.42 (`SUMMARY_MAX=834`, stops after 3 unanswered tries) and `magazine-summary-feed` on LXC 305 (`scripts/feed_summaries.py`, copy in `/opt/magazine-feed/`). Stop: `systemctl stop` on both. A reboot ends them; the cap then has to be lowered by what was done. 900 plus the 14 before it should end at about 69%, or 75% if the 6% was rounded down: adjust it to the user's next reading. At about a minute per issue it takes until about 01:00, later if the archive.org import (301 issues with text and no summary at 11:44) doesn't supply enough in time.

## Next Step
1. Check the Grok run (`journalctl -u magazine-grok-run` on 192.168.0.42) and ask the user for the percentage. Cancel what is left in the queue when it ends. Ask before any other bulk run.
2. Check the first automatic catalog run on or after 2026-12-26 (`journalctl -u magazine-source-catalog`; code: `magindex/sources/catalog.py`, `sites.py`).
3. For the user: choose on `/duplicates`, pick between the 2 guide duplicates (sizes in `TASKS.md`), try OPDS in a reader app.
