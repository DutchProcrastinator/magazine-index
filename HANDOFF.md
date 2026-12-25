# Handoff

## Completed (2026-12-25)
- Deleting in the app (issue, selection, whole magazine) with `/trash`; tested live with a throwaway magazine. Not possible yet in most Guides/RPG folders (permissions, see `TASKS.md`).
- Reading progress on the server with `/reading` (continue, up next, read later, finished) and marking in bulk.
- `/duplicates`: shows which pages one scan has and the other lacks. All 37 scans were read; 16 issues wait for a choice.
- EPUB reader; the 87 game books are indexed.
- `/review` is empty: 10 corrections, 327 wrong cover reads dismissed. inCite Video Gaming #9 moved to its own folder.
- Cleanup (only `HANDOFF.md` changed): old sources branch, its worktree and the crawl folders deleted, on the PC and on LXC 305. All its commits are on `main`.

- One-off EDGE run (night of 2026-12-25): 127 of 187 issues OCRed, 55 summarised (49 Claude, 6 agy), no failures; the takeover by agy worked. The rest was cancelled at the usage limits.
- Grok for summaries: `worker/summarize.py` sends it the text on stdin (`SUMMARY_ORDER=grok`), deployed. Used for EDGE #54-#67 (items 1664-1677), saved, no failures.
- Importer for archive.org's OCR text (`magindex/sources/ocr_text.py`), deployed. The full run was started 2026-12-25 10:27 as transient unit `magazine-ocr-import` on LXC 305 (3,754 archive.org items to look up). Log: `journalctl -u magazine-ocr-import`; stop: `systemctl stop magazine-ocr-import`. It pauses 03:00–06:00. A stopped run, or one ended by a reboot, goes on where it was when started again.

## Current State
- **EDGE, still to do:** 58 issues have OCR but no summary; 60 more (#125, July 2003, and later) need both. Nothing is queued or running. Item IDs: `/tmp/claude-run-ids` on LXC 305 (lost at a reboot).
- Grok (Cursor `agent` CLI on 192.168.0.42, 2-week trial from 2026-12-25): `grok-4.7-medium` takes 60-100 s and about 76k input + 11k output tokens per issue. Low effort was no faster or cheaper. It lists more entries than Claude (80-90 against 45-60); titles and scores match the OCR text about as well. The CLI doesn't show the limit; the user reads it: 1% of the week after the first 4 issues, still 1% while the 13th was done (may lag).
- `main`: 288 tests passed at the last code change; everything deployed, committed and pushed.
- DB from before the review work: `/var/lib/magazine-index/magindex.before-review.sqlite` on LXC 305. Delete it, and the older `magindex.before-idfix.sqlite`, once everything looks right.
- PU #58 and #59 are corrected in the metadata; the files are still named `058.PDF` (is #59) and `059.PDF` (is #58).
- The new listings were read on the PC, so the catalog timer only re-reads each once it is older than its `Site.days`. 4,878 fanac.org issues have no language label.
- The 2026-12-23 03:00 Drive backup has to rename the moved guides (`--track-renames`), not upload them again. Not checked; the log is on the Proxmox host (ask first).
- First automatic runs still to be seen: weekly catalog timer (2026-12-26, `journalctl -u magazine-source-catalog`) and the downloader's pause 03:00–06:00.
- World Radio History: 454 of 85,260 issues have no year. After changing `wrh_name`, run `scripts/wrh_rename.py --apply` on LXC 305 instead of crawling again.
- `magazine-summary` on 192.168.0.42 is stopped and disabled: don't re-enable it or start bulk summary runs without asking. codex is out until 2027-01-13, so `magazine-vision` backs off until then. The 93 `error` jobs are old attempts; those issues have a summary.

## Next Step
1. If the user agrees: summarise the remaining EDGE issues with Grok, the 58 with OCR first (`SUMMARY_ORDER=grok`, `SUMMARY_STOP_AFTER=3`, `SUMMARY_EXIT_EMPTY=1`, as a transient unit). Ask before any bulk run.
2. Check the first automatic catalog run on or after 2026-12-26 (`journalctl -u magazine-source-catalog`; code: `magindex/sources/catalog.py`, `sites.py`).
3. For the user: choose on `/duplicates`, pick between the 2 guide duplicates (sizes in `TASKS.md`), try OPDS in a reader app.
