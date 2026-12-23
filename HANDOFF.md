# Handoff

## Completed (2026-12-23)
- Imported the last three listings on LXC 305: iapsop.com (39,644 issues), uschess.org (1,461) and kitelife.com (68). All 62 smaller sites are in now, 233,687 issues; the counts of the 39 newest match what was read on the PC. No crawls are running.
- First real download from a new site: Kite Lines Vol. 9 No. 4 (kitelife.com), filed as a new magazine; cover and pages checked in the app, `/find` shows it as in the library. The other new sites' downloads are untested beyond one file each being a real PDF.
- No code changed this session, only `HANDOFF.md`.

## Current State
- `main`: 255 tests passed at the last code change (7ff0c03); everything deployed, committed and pushed.
- The new listings were read on the PC, so the catalog timer only re-reads each once it is older than its `Site.days`. 4,878 fanac.org issues have no language label.
- The branch `claude/more-sources-4419bb`, its worktree and `.claude/source-crawls/` are no longer needed (user hasn't said to delete them). Same for the old `/opt/magazine-index/.claude` on LXC 305 (836 KB).
- The 2026-12-23 03:00 Drive backup has to rename the moved guides (`--track-renames`), not upload them again. Not checked; the log is on the Proxmox host (ask first).
- First automatic runs still to be seen: weekly catalog timer (2026-12-26, `journalctl -u magazine-source-catalog`) and the downloader's pause 03:00–06:00.
- `/var/lib/magazine-index/magindex.before-idfix.sqlite` on LXC 305 is the DB from before the id repair; delete it once everything looks right.
- World Radio History: 454 of 85,260 issues have no year. After changing `wrh_name`, run `scripts/wrh_rename.py --apply` on LXC 305 instead of crawling again.
- `magazine-summary` on 192.168.0.42 is stopped and disabled: don't re-enable it or start bulk summary runs without asking. codex is out until 2027-01-13, so `magazine-vision` backs off until then. The 93 `error` jobs are old attempts; those issues have a summary.

## Next Step
1. Check the first automatic catalog run after 2026-12-26 (`journalctl -u magazine-source-catalog`; code: `magindex/sources/catalog.py`, `sites.py`).
2. For the user: pick the better scan of 13 magazine and 2 guide duplicates, go through `/review`, try OPDS in a reader app. Details in `TASKS.md`.
