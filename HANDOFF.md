# Handoff

## Completed (2026-12-22)
- `/available/{series_id}` and `/gaps`: archive.org issues the library lacks, weekly check (`magindex/sources/__init__.py`, `archive_org.py`).
- `/find`: search for any magazine, on any subject (`magindex/sources/find.py`, `find.html`).
- Local index behind `/find` (`magindex/sources/index.py`, `sources.sqlite`, `magazine-source-index.timer`): 419,556 items after the first full crawl.
- `/find/set/{ident}` lists the issues inside a multi-issue item (`find_set.html`); file lists are kept for 30 days and reused by the weekly check.

- Downloads from the gaps pages: `/available/{series_id}` → queue → `magazine-download.service` (`magindex/download.py`). Tried live with EDGE #324 and ColecoVision Experience Vol. 1 #2.
- Six more sources (`magindex/sources/catalog.py`, `sites.py`): World Radio History, VintageApple, Bitsavers, Pix's Origin Adventures, MSX Computer Magazine and RetroMags (look only). Used by `/find`, `/available` and the download queue. Fetching was tried against each site; nothing was filed into the library from them yet.
- Sources can be switched on/off in the settings; `/browse` lists everything the sources have by genre → magazine → issues (`magindex/sources/browse.py`). For this the archive.org index now also stores each item's collections, which took one extra full crawl (started 2026-12-22 19:45).
- Downloading from `/find`, `/find/set/{ident}` and `/browse/title/…`, also for magazines not in the library yet (`download.enqueue_offers`, `pick.js`). Tried with real downloads from archive.org, Bitsavers and MSX Computer Magazine into a throwaway library; nothing new was filed into the real one.
- 66 files moved out of shared folders into 8 series of their own (`scripts/split_series.py`, logged in `sort-moves.tsv`); item ids kept.
- `VideoGame Issue 01` and 125 other issues in Spanish, Portuguese and Japanese deleted; 11 undated issues dated (`scripts/fill_undated.py`); `/review` hides misreads that neighbouring issues disprove (`meta.disproved`, "Show all" brings them back).
- Guides and RPG books sorted into fixed folders (`scripts/sort_books.py`, 2,861 moves). The scan had a bug that this brought up: a moved file could take over the entry of a long-deleted identical copy, and its own entry was flagged missing. Fixed in `scan.py`, and 584 entries got their old ids back.

## Current State
- The 500-delete limit is out of `scripts/backup-magazines-gdrive`, but the copy on the Proxmox host (`/usr/local/bin/`) still has to be replaced (ask first).
- The Drive backup of 2026-12-23 03:00 has the moved guides to process: it should rename them on Drive (`--track-renames`), not upload them again. Not checked yet; log on the Proxmox host (ask first).
- `/var/lib/magazine-index/magindex.before-idfix.sqlite` on LXC 305 is the DB from before the id repair; it can go once everything looks right.
- World Radio History's listing is in (2026-12-22): 85,260 issues, about 790 magazine names, 454 issues without a year. Names come from the site's folders (`wrh_name` in `sites.py`); after changing that rule run `scripts/wrh_rename.py --apply` on LXC 305 instead of crawling again.
- 162 tests pass (one needs fastapi + httpx). Everything is deployed, committed and pushed.
- The nightly index update was run once by hand (6,306 changes); its first timer run is 2026-12-23 around 02:00. Log: `journalctl -u magazine-source-index`.
- The library mount in LXC 305 is writable, but the app and scan services stay read-only (`ProtectSystem=strict`). Only `magazine-download` may write there. Its night pause (03:00–06:00) hasn't been seen live yet.
- OCR/summary queue is empty: 353 summaries done. The 93 jobs with status `error` are old attempts; those issues all have a summary now.
- `magazine-summary` on 192.168.0.42 is stopped and disabled: don't re-enable it or start bulk summary runs without asking. codex is out until 2027-01-13, so `magazine-vision` (cover reads) backs off until then.
- OPDS (`/opds`) hasn't been tried in a real reader app (needs the user's phone/tablet: Panels, Chunky or Mihon; check PSE streaming).

## Next Step
1. For the user: pick the better scan of 13 duplicates, `/review`, and try OPDS in a reader app. Details in `TASKS.md`.
