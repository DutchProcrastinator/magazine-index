# Handoff

## Completed (2026-12-22)
- `/available/{series_id}` and `/gaps`: archive.org issues the library lacks, weekly check (`magindex/sources/__init__.py`, `archive_org.py`).
- `/find`: search for any magazine, on any subject (`magindex/sources/find.py`, `find.html`).
- Local index behind `/find` (`magindex/sources/index.py`, `sources.sqlite`, `magazine-source-index.timer`): 419,556 items after the first full crawl.
- `/find/set/{ident}` lists the issues inside a multi-issue item (`find_set.html`); file lists are kept for 30 days and reused by the weekly check.

## Current State
- 69 tests pass. Everything is deployed, committed and pushed.
- The nightly index update was run once by hand (6,306 changes); its first timer run is 2026-12-23 around 02:00. Log: `journalctl -u magazine-source-index`.
- The library mount in LXC 305 is writable, but the app and scan services stay read-only (`ProtectSystem=strict`). Only the download worker may get `ReadWritePaths`.
- OCR/summary queue is empty: 353 summaries done. The 93 jobs with status `error` are old attempts; those issues all have a summary now.
- `magazine-summary` on 192.168.0.42 is stopped and disabled: don't re-enable it or start bulk summary runs without asking. codex is out until 2027-01-13, so `magazine-vision` (cover reads) backs off until then.
- OPDS (`/opds`) hasn't been tried in a real reader app (needs the user's phone/tablet: Panels, Chunky or Mihon; check PSE streaming).

## Next Step
1. Download worker, see "Downloader" in `TASKS.md`: pick issues on `/available` and `/find`, fetch one at a time (resumable, size check), file them without overwriting, log in `sort-moves.tsv`, and not during the Drive backup (03:00). A title not in the library yet needs a new folder and series.
   Files: `magindex/jobs.py`, `magindex/sources/find.py`, `magindex/sources/archive_org.py`.

Other open work (13 duplicates to pick by hand, same-number items to split, more sources) is in `TASKS.md`.
