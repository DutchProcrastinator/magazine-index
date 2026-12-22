# Handoff

## Completed (2026-12-22)
- Downloads, sources on/off, `/find`, `/browse` and six small sites (`magindex/download.py`, `magindex/sources/`): deployed. Tried with real downloads; only two issues have been filed into the real library.
- Library clean-up: 8 series split off (`scripts/split_series.py`), 126 non-English/Dutch issues deleted, 11 undated issues dated, `/review` hides disproved cover misreads.
- Guides and RPG books sorted into fixed folders (`scripts/sort_books.py`, 2,861 moves, then 13 renames for platform editions).
- Scanner fix (`magindex/scan.py`, `tests/test_scan.py`): a moved file no longer takes over the entry of a long-deleted identical copy. 584 entries got their old ids back.
- Drive backup: no delete limit anymore (`scripts/backup-magazines-gdrive`, installed on the Proxmox host).

## Current State
- `main`: 162 tests pass, everything deployed, committed and pushed.
- **Unmerged work:** local branch `claude/more-sources-4419bb` (88e3e7b, not pushed, not deployed) adds 17 sites to `magindex/sources/sites.py`; 206 tests pass there according to its session. 16 sites are read and checked. fanac.org was stopped at 1,351 of ~2,300 pages and must start over (just over 2 hours). Merging conflicts in `DECISIONS.md`.
- Its trial listings and logs are in `.claude/source-crawls/` (gitignored, one data dir per site: `d_<site>/sources.sqlite`).
- The 2026-12-23 03:00 Drive backup has to rename the moved guides (`--track-renames`), not upload them again. Not checked; the log is on the Proxmox host (ask first).
- First automatic runs still to be seen: nightly index update (2026-12-23 ~02:00, `journalctl -u magazine-source-index`) and the downloader's pause 03:00–06:00.
- `/var/lib/magazine-index/magindex.before-idfix.sqlite` on LXC 305 is the DB from before the id repair; delete it once everything looks right.
- World Radio History: 454 of 85,260 issues have no year. After changing `wrh_name`, run `scripts/wrh_rename.py --apply` on LXC 305 instead of crawling again.
- `magazine-summary` on 192.168.0.42 is stopped and disabled: don't re-enable it or start bulk summary runs without asking. codex is out until 2027-01-13, so `magazine-vision` backs off until then. The 93 `error` jobs are old attempts; those issues have a summary.

## Next Step
1. Finish the new sources, in the worktree `.claude/worktrees/more-sources-4419bb` (or a checkout of the branch): read fanac.org in full with a throwaway data dir (`MAGINDEX_DATA=<dir> MAGINDEX_CACHE=<dir> python3 -m magindex.sources.catalog --site fanac.org --force`), check names, dates and a few files.
2. Merge the branch into `main`, run the tests, deploy. The weekly catalog timer (or `--site NAME`) then reads the sites on LXC 305. Files: `magindex/sources/sites.py`, `tests/test_sites.py`, `DECISIONS.md`.
3. For the user: pick the better scan of 13 magazine and 2 guide duplicates, go through `/review`, try OPDS in a reader app. Details in `TASKS.md`.
