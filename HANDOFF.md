# Handoff

## Completed (2026-12-23)
- 39 more sources (62 sites in all), deployed and listings imported on LXC 305 (list and rejected sites in `DECISIONS.md`). One file per downloadable site was checked to be a real PDF. Deployed with plain `rsync` (no `--delete`), not with `deploy/deploy.sh`.
- `/find` starts from the text index: 9 s → 0.1 s (`catalog.py`, CROSS JOIN).
- `scripts/listings_export.py` / `scripts/listings_import.py`: move listings read on the PC to the LXC.
- fanac.org read in full (23,041 issues). Yesterday's run had no error in its log; it was cut off, probably when that session ended.
- 17 more sources merged and deployed (`magindex/sources/sites.py`, `catalog.py`, `tests/test_sites.py`); listings imported on LXC 305 and compared with the library.
- MT Void's folders count as one magazine (`FANAC_PART_RE` in `sites.py`).
- `deploy/deploy.sh` no longer copies `.claude/` to the server.

## Current State
- Crawls on the PC as user units `magcrawl-*` (log and listing in `/tmp/magprobe/log`, `/tmp/magprobe/d`, gone after a reboot): iapsop.com, uschess.org and kitelife.com were still running when this was written. They keep running without a Claude session, but nothing imports them by itself: once a log ends in `SITE: N issues`, run `bash /tmp/magprobe/import_to_lxc.sh SITE...` (export, copy, import; skips unfinished ones), then remove this line. If lost, the weekly catalog timer reads them on the LXC.
- `main`: 255 tests pass, everything deployed, committed and pushed.
- 17 more sites merged and deployed 2026-12-23 (`magindex/sources/sites.py`). Their listings (70,379 issues) were read on the PC and imported on LXC 305, so the catalog timer only re-reads them once they are 30 days old. 4,878 fanac.org issues have no language label. No real download from the new sites has been filed yet.
- The branch `claude/more-sources-4419bb`, its worktree and `.claude/source-crawls/` are no longer needed (user hasn't said to delete them). Same for the old `/opt/magazine-index/.claude` on LXC 305 (836 KB).
- The 2026-12-23 03:00 Drive backup has to rename the moved guides (`--track-renames`), not upload them again. Not checked; the log is on the Proxmox host (ask first).
- First automatic runs still to be seen: weekly catalog timer (2026-12-26, `journalctl -u magazine-source-catalog`) and the downloader's pause 03:00–06:00.
- `/var/lib/magazine-index/magindex.before-idfix.sqlite` on LXC 305 is the DB from before the id repair; delete it once everything looks right.
- World Radio History: 454 of 85,260 issues have no year. After changing `wrh_name`, run `scripts/wrh_rename.py --apply` on LXC 305 instead of crawling again.
- `magazine-summary` on 192.168.0.42 is stopped and disabled: don't re-enable it or start bulk summary runs without asking. codex is out until 2027-01-13, so `magazine-vision` backs off until then. The 93 `error` jobs are old attempts; those issues have a summary.

## Next Step
0. Import the listings of iapsop.com, uschess.org and kitelife.com (see Current State).
1. Download one issue from a new site through `/find` and check that it is filed correctly (`magindex/download.py`, `magindex/sources/catalog.py`; log: `journalctl -u magazine-download`).
2. For the user: pick the better scan of 13 magazine and 2 guide duplicates, go through `/review`, try OPDS in a reader app. Details in `TASKS.md`.
