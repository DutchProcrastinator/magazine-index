# Handoff

## Completed (2026-12-25)
- Reading progress on the server with `/reading` (continue, up next, read later, finished) and marking in bulk.
- `/duplicates`: shows which pages one scan has and the other lacks. All 37 scans were read; 16 issues wait for a choice.
- EPUB reader; the 87 game books are indexed.
- `/review` is empty: 10 corrections, 327 wrong cover reads dismissed. inCite Video Gaming #9 moved to its own folder.

## Current State
- `main`: 268 tests pass; everything deployed, committed and pushed.
- DB from before the review work: `/var/lib/magazine-index/magindex.before-review.sqlite` on LXC 305. Delete it, and the older `magindex.before-idfix.sqlite`, once everything looks right.
- PU #58 and #59 are corrected in the metadata; the files are still named `058.PDF` (is #59) and `059.PDF` (is #58).
- The new listings were read on the PC, so the catalog timer only re-reads each once it is older than its `Site.days`. 4,878 fanac.org issues have no language label.
- The branch `claude/more-sources-4419bb`, its worktree and `.claude/source-crawls/` are no longer needed (user hasn't said to delete them). Same for the old `/opt/magazine-index/.claude` on LXC 305 (836 KB).
- The 2026-12-23 03:00 Drive backup has to rename the moved guides (`--track-renames`), not upload them again. Not checked; the log is on the Proxmox host (ask first).
- First automatic runs still to be seen: weekly catalog timer (2026-12-26, `journalctl -u magazine-source-catalog`) and the downloader's pause 03:00–06:00.
- World Radio History: 454 of 85,260 issues have no year. After changing `wrh_name`, run `scripts/wrh_rename.py --apply` on LXC 305 instead of crawling again.
- `magazine-summary` on 192.168.0.42 is stopped and disabled: don't re-enable it or start bulk summary runs without asking. codex is out until 2027-01-13, so `magazine-vision` backs off until then. The 93 `error` jobs are old attempts; those issues have a summary.

## Next Step
1. Check the first automatic catalog run after 2026-12-26 (`journalctl -u magazine-source-catalog`; code: `magindex/sources/catalog.py`, `sites.py`).
2. For the user: choose on `/duplicates`, OK the 5 foreign issues for deletion (see `TASKS.md`), pick between the 2 guide duplicates, try OPDS in a reader app.
