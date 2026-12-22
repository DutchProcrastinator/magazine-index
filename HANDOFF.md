# Handoff

## Completed (2026-12-22)
- `/available/{series_id}` and `/gaps`: archive.org issues the library lacks, weekly check (`magindex/sources/__init__.py`, `archive_org.py`).
- `/find`: search for any magazine, on any subject (`magindex/sources/find.py`, `find.html`).
- Local index behind `/find` (`magindex/sources/index.py`, `sources.sqlite`, `magazine-source-index.timer`): 419,556 items after the first full crawl.
- `/find/set/{ident}` lists the issues inside a multi-issue item (`find_set.html`); file lists are kept for 30 days and reused by the weekly check.

- Downloads from the gaps pages: `/available/{series_id}` → queue → `magazine-download.service` (`magindex/download.py`). Tried live with EDGE #324 and ColecoVision Experience Vol. 1 #2.
- Six more sources (`magindex/sources/catalog.py`, `sites.py`): World Radio History, VintageApple, Bitsavers, Pix's Origin Adventures, MSX Computer Magazine and RetroMags (look only). Used by `/find`, `/available` and the download queue. Fetching was tried against each site; nothing was filed into the library from them yet.
- Sources can be switched on/off in the settings; `/browse` lists everything the sources have by genre → magazine → issues (`magindex/sources/browse.py`). For this the archive.org index now also stores each item's collections, which took one extra full crawl (started 2026-12-22 19:45).

## Current State
- World Radio History's first listing was started 2026-12-22 19:35 as a one-off on LXC 305 (about an hour or more): `journalctl -u magazine-wrh-first`. If it failed: `systemctl start magazine-source-catalog`.
- 143 tests pass (one needs fastapi + httpx). Everything is deployed, committed and pushed.
- The nightly index update was run once by hand (6,306 changes); its first timer run is 2026-12-23 around 02:00. Log: `journalctl -u magazine-source-index`.
- The library mount in LXC 305 is writable, but the app and scan services stay read-only (`ProtectSystem=strict`). Only `magazine-download` may write there. Its night pause (03:00–06:00) hasn't been seen live yet.
- OCR/summary queue is empty: 353 summaries done. The 93 jobs with status `error` are old attempts; those issues all have a summary now.
- `magazine-summary` on 192.168.0.42 is stopped and disabled: don't re-enable it or start bulk summary runs without asking. codex is out until 2027-01-13, so `magazine-vision` (cover reads) backs off until then.
- OPDS (`/opds`) hasn't been tried in a real reader app (needs the user's phone/tablet: Panels, Chunky or Mihon; check PSE streaming).

## Next Step
1. Download from `/find` and `/browse` through the same queue. The queue needs a series now (`download.series_id`), so a title not in the library yet needs a new `! English/<Title>/` or `! Dutch/<Title>/` folder first (`download.run`, `download.folder`).
   Files: `magindex/download.py`, `magindex/sources/find.py`, `find.html`, `find_set.html`.

Other open work (13 duplicates to pick by hand, same-number items to split) is in `TASKS.md`.
