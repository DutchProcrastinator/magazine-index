# Handoff

## Completed (2026-12-25)
- Reading progress on the server with `/reading` (continue, up next, read later, finished) and marking in bulk.
- `/duplicates`: shows which pages one scan has and the other lacks. All 37 scans were read; 16 issues wait for a choice.
- EPUB reader; the 87 game books are indexed.
- `/review` is empty: 10 corrections, 327 wrong cover reads dismissed. inCite Video Gaming #9 moved to its own folder.
- Cleanup (only `HANDOFF.md` changed): old sources branch, its worktree and the crawl folders deleted, on the PC and on LXC 305. All its commits are on `main`.

- Started a one-off OCR + summary run on Claude, with agy as takeover (no code changed).

## Current State
- **Check on resume:** the run covers the EDGE issues without OCR, oldest first (item IDs in `/tmp/claude-run-ids` on LXC 305), and runs entirely on the LXCs. At 00:58 on 2026-12-25: 10 OCRed and summarised, no failures (8 by Claude Sonnet, then Opus to use the limit faster).
  - Until 01:59: transient units `claude-summary-1` and `-2` on 192.168.0.42 (Claude only).
  - `claude-then-agy` on 192.168.0.42 (`/root/claude-then-agy.sh`): only if Claude hits its limit before 01:59, agy goes on with `gemini-4-carbon-high` for one session only: until its 5-hour limit or 02:55 (before the Drive backup). Then it cancels what is left. The takeover itself is untested; a short agy call with that model worked.
  - `claude-run-failsafe.timer` on LXC 305 cancels leftovers at 02:55:30.
- `main`: 268 tests passed at the last code change (not rerun for the cleanup); everything deployed, committed and pushed.
- DB from before the review work: `/var/lib/magazine-index/magindex.before-review.sqlite` on LXC 305. Delete it, and the older `magindex.before-idfix.sqlite`, once everything looks right.
- PU #58 and #59 are corrected in the metadata; the files are still named `058.PDF` (is #59) and `059.PDF` (is #58).
- The new listings were read on the PC, so the catalog timer only re-reads each once it is older than its `Site.days`. 4,878 fanac.org issues have no language label.
- The 2026-12-23 03:00 Drive backup has to rename the moved guides (`--track-renames`), not upload them again. Not checked; the log is on the Proxmox host (ask first).
- First automatic runs still to be seen: weekly catalog timer (2026-12-26, `journalctl -u magazine-source-catalog`) and the downloader's pause 03:00–06:00.
- World Radio History: 454 of 85,260 issues have no year. After changing `wrh_name`, run `scripts/wrh_rename.py --apply` on LXC 305 instead of crawling again.
- `magazine-summary` on 192.168.0.42 is stopped and disabled: don't re-enable it or start bulk summary runs without asking. codex is out until 2027-01-13, so `magazine-vision` backs off until then. The 93 `error` jobs are old attempts; those issues have a summary.

## Next Step
1. Check the run: `/jobs` in the app, `journalctl -u 'claude-summary-*' -u claude-then-agy` on 192.168.0.42 and `journalctl -u claude-run-failsafe` on LXC 305. All of these should be gone and no EDGE job left queued or running. Read a few summaries; requeue cancelled issues only if the user asks.
2. Check the first automatic catalog run on or after 2026-12-26 (`journalctl -u magazine-source-catalog`; code: `magindex/sources/catalog.py`, `sites.py`).
3. For the user: choose on `/duplicates`, pick between the 2 guide duplicates (sizes in `TASKS.md`), try OPDS in a reader app.
4. Grok for summaries: the user plans to add a 2-week trial (said in the night of 2026-12-25: "tomorrow"). Try it on a few issues first (`SUMMARY_ORDER=grok`, `GROK_MODEL`). `llm.py` passes the text to it as one argument, which Linux caps at 128 KiB, so `worker/summarize.py` needs another way in, as it has for agy.
