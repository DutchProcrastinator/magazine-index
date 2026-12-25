# magazine-index

Organise and search a personal magazine library (CBZ/CBR/PDF). Mostly PC/video game magazines so far, but any subject belongs in it.

## Library
- Root: `~/mnt/6tb/! Magazines/` (rclone mount of `data1-smb:storage/6tb`; originally `/run/media/$USER/6TB`).
- Sorted: `! English/<Title>/` (year subfolders for big series: EDGE, PC Gamer UK/USA, GamePro, Game Informer, OXM, OPM, PSM, Tips & Tricks, Next Generation), `! Dutch/`.
- Unsorted pile: `! 2 Sort/`. Strategy guides go to `~/mnt/6tb/! Guides/Strategy Guides/`.
- `! Guides/`: `Strategy Guides/` (one game per book, game name first, `Title, The - Publisher`), `Cheats & Tips/` (many games per book), a folder each for recurring titles (`Tips & Tricks/<year>/`, `S.W.A.T.Pro/`, `Game Player's Strategy Guides/`), `Game Books & Fiction/`, `Gamespot_Gamefaqs_TXTs/` (never indexed), `.collection files/` (lists, covers and metadata of the original sets, hidden from the app). `! RPG/<system>/`, Call of Cthulhu by type with the product code at the end of the name. Sorted by `scripts/sort_books.py` (makes a plan first, `--apply` carries it out).
- Keep only English and Dutch magazines, on any subject. Never delete or reject a magazine because it isn't about games.

## Rules
- Never overwrite: use `mv -n`/skip existing. Log every move to `! Magazines/sort-moves.tsv` (old<TAB>new).
- rclone mount renames can fail transiently (EIO): retry a few times.
- Log permanent deletes to `! Magazines/sort-deletes.tsv`. Buyer's guides, supplements, catalogs and promo items may be deleted without asking. Sorting scripts: `scripts/`.
- Confirm before permanent deletes; quarantine first when classification is a judgement call.
- Run Python reading library data with `-I`.

## App host
- LXC 305 `magazine-index`: `ssh root@192.168.0.44`, Ubuntu 26.04, 4 cores, 4 GB RAM. The app and its DB live here and are backed up by vzdump.
- The library is bind-mounted read-write at `/srv/storage/6tb`; the app and scan services see it read-only (`ProtectSystem=strict`), and only a downloader may get `ReadWritePaths` for it. Host path: `/media/External-6TB` (NTFS).
- The DB stores paths relative to library roots that can be changed in settings, so a move to Google Drive or a disk swap means changing the root and rescanning.
- OCR runs on demand for selected issues only.

## Stack & commands
- Python 3.14 + FastAPI/Jinja + plain JS, SQLite (WAL). Package `magindex/` (parse, scan, pages, epub, reading, duplicates, app).
- Service on LXC 305: `magazine-index` (systemd, user `magindex`, port 8080); code `/opt/magazine-index`, DB `/var/lib/magazine-index`, cache `/var/cache/magazine-index`.
- Deploy: `deploy/deploy.sh`. Tests: `python3 -m pytest -q tests`. Browser-test at `http://192.168.0.44:8080` (not the public domain).
- Templates link JS/CSS via `{{ asset('file') }}` and covers via `{{ cover_url(id) }}` (mtime-versioned URLs), never bare `/static/...` or `/cover/...` paths.
- `magazine-scan.timer` (hourly) runs the incremental scan, then `--thumbs` for new items; log: `journalctl -u magazine-scan`. `unrar` is installed on the LXC for solid RARs (the app's libarchive can't read them; repack those as CBZ).
- Scanner on LXC (as `magindex`, with `MAGINDEX_DATA`/`MAGINDEX_CACHE` set): `.venv/bin/python -m magindex.scan [--reparse|--thumbs]`. `--thumbs` resumes (skips existing thumbs) and logs per item with ETA; run it with `PYTHONUNBUFFERED=1`, log to `/tmp/thumbs.log`.
- The Google Drive backup has priority on the library disk: don't run disk-heavy jobs (thumbs, OCR) while it uploads unless the user says so.
- pdfium isn't thread-safe: use `pages._pdfium(urgent)`. Reader requests must keep priority over cover rendering.
- Metadata layers (`magindex/meta.py`): manual edit (`item_edit`) > filename parse > cover suggestion (`suggestion`, source `cover`). `item` holds effective values; call `meta.apply()` after changing any layer. Series metadata lives on `series` (kept when empty).
- Cover vision worker: `worker/cover_vision.py` on `root@192.168.0.42` as `magazine-vision.service` (`deploy/deploy-vision.sh`), uses `/opt/homelab-bot/bin/llm.py` (codex). Cover year/month only count if the quoted printed date contains them.
- OCR: `magindex/ocr.py` (Tesseract → `page_text` + FTS5 `page_fts`, status in `item_ocr`); never `INSERT OR REPLACE` into `page_text` (skips the FTS delete trigger). OCR and summaries go through the `job` queue (`magindex/jobs.py`): OCR runs in the app one at a time; summary jobs are claimed by `magazine-summary.service` (`worker/summarize.py --queue`, `/opt/magazine-vision/` on 192.168.0.42, deployed by `deploy/deploy-vision.sh`) → `item_summary`.
- Text from archive.org: `python -m magindex.sources.ocr_text [--series ID] [--limit N] [--dry-run]` fills `page_text` for issues whose file there has the same size and MD5; two pages are checked with Tesseract. `item_ocr.source` says where the text came from (NULL = our own). Items looked up are remembered in `ocr_lookup` for 90 days. By hand only.
- `agy` summaries: `SUMMARY_ORDER=agy` in `worker/summarize.py` (text on stdin; too big for argv). Outside an SSH session agy needs `SSH_CONNECTION` set to any value, or login fails.
- `grok` summaries: `SUMMARY_ORDER=grok` (Cursor `agent` CLI, `GROK_MODEL`, default `grok-4.7-medium`), also on stdin. The prompt must tell it to use no tools, or it searches the empty workspace first (10x the tokens).
- Live job status: `jobs.overview()` → `/api/jobs/status` → `static/jobstatus.js`.
- Books libraries (`library.kind='books'`) use the folder view (`_folder_view`, `folder.html`); magazines use series → years.
- Reading state: `magindex/reading.py`, table `reading` (page, share, done, later); readers report through `static/progress.js` → `POST /api/progress`, which keeps a copy in localStorage until the server has it. Page `/reading`.
- EPUB: `magindex/epub.py`, format `epub`: chapters take the place of pages (`item.pages` = chapter files), no page images, so `/page` and PSE don't apply. Files at `/epub/{id}/{path}` with a CSP that blocks scripts; reader `epub.html` + `static/epub.js`. "OCR" of an EPUB just stores its text.
- Duplicate scans: `magindex/duplicates.py`, `/duplicates`: lines up the pages of scans by dHash (`page_hash`), notes the choice (`dupe_choice`). Deleting is done by hand with `scripts/apply_duplicates.py` (dry run by default). `python -m magindex.duplicates` reads new duplicates.
- OPDS 1.2 + PSE: `magindex/opds.py` at `/opds`; originals at `/file/{id}`.
- Outside sources: `magindex/sources/` (one module per site, `archive_org.py`) → `source_item`; `sources.compare()` works out live what the library lacks (`/gaps`, `/available/{series_id}`). `compare()` never downloads. Files in mixed sets that seem to be another magazine (`names_other`) count as unsure. Weekly `magazine-sources.timer`; by hand: `python -m magindex.sources --series ID`. One request per second, never in parallel (file lock `archive_org.lock` in the data dir, shared by the app, the weekly check and the downloader; one download may stream alongside).
- Downloads: `magindex/download.py`, table `download`, queued from `/available/{series_id}` (`enqueue`) or from `/find`, `/find/set/{ident}` and `/browse/title/…` (`POST /downloads` → `enqueue_offers`, UI in `_pick_bar.html` + `static/pick.js`), shown on `/jobs`. Rows for a magazine that isn't in the library have `series_id` NULL and a `name` + `language`; the worker makes `! <Language>/<name>/` and the series with the first issue. The server looks every pick up again (`find.offer_of`), it never trusts titles or numbers from the page. The worker is `magazine-download.service`, the only service that may write to the library (`ReadWritePaths` is `/srv/storage/6tb/! Magazines`: change it when the root changes). Steps: local partial file in `/var/cache/magazine-index/downloads` (resumes) → size + MD5 check → copy into the series' folder, never overwriting → index → line in `! Magazines/sort-downloads.tsv` (url<TAB>path). Paused 03:00–06:00 for the Drive backup (`MAGINDEX_DOWNLOAD_QUIET`). Log: `journalctl -u magazine-download`. A new source also needs `pick_file()` and `open_file()`.
- Several issues in one month (weeklies) are told apart by the day in the title (`parse.day_of`) or by number (`sources._same_issue`). Pass `title` along with items given to `sources._status`.
- Search at other sites: `/find` → `magindex/sources/find.py`. archive.org is searched in the local index; "Search live" or "Any language" asks the site (cached 15 min). A new source needs a module with `find(words, years) -> (hits, total)` (and `search()` for the weekly check) plus an entry in `find.SOURCES`.
- Smaller sites (World Radio History, VintageApple, Bitsavers, Pix's Origin Adventures, MSX Computer Magazine, RetroMags and 56 more, see `SITES` in `sites.py`): `magindex/sources/catalog.py` (reader, `web_offer` table in `sources.sqlite`, robots.txt, pauses) + `sites.py` (one crawl function and `Site` entry per site). Searches only use the stored listing. RetroMags is look-only (`downloads=False`: its downloads are for members). muzines.co.uk, retro-commodore.eu and uschess.org are look-only too (read on the site, files forbidden by robots.txt, no automated mirroring). `Site.files`: the files are on another host; `Site.query_files`: idents contain a query (`page?download=57:…`). Crawlers are tested on pieces of the real pages in `tests/test_sites.py`; try a changed one with a throwaway `MAGINDEX_DATA`. Weekly `magazine-source-catalog.timer` reads listings older than `Site.days`; by hand: `python -m magindex.sources.catalog --site NAME [--force]`. World Radio History answers 429 when asked faster than every few seconds. A crawl can't resume and fanac.org takes 2 hours: start long ones as their own unit (`systemd-run`), not as a child of the session. To add listings read on the PC: `scripts/listings_export.py` → copy → `scripts/listings_import.py` on the LXC. Read robots.txt with its comments before adding a site: some state terms there.
- Sources can be switched off in the settings (`source_off` table; `sources.switched_off()`, `find.enabled()`): off means not shown, searched, checked or crawled, but stored listings and offers stay. Anything new that uses sources must respect it.
- Browser at `/browse` (genre → magazine → issues): `magindex/sources/browse.py`, `browse_*` tables in `sources.sqlite`, rebuilt in the background when a listing changed (seconds; by hand: `python -m magindex.sources.browse`). Genres map archive.org collections (`browse.GENRES`), small sites have `Site.genre`. Raise `browse.VERSION` after changing grouping or genres.
- Route tests need fastapi and httpx (skipped without): run pytest from a venv with `requirements.txt` + `pytest httpx`.
- Index of archive.org's `magazine_rack` (English, Dutch, unlabelled): `magindex/sources/index.py` → `sources.sqlite` in the data dir (rebuildable). Nightly `magazine-source-index.timer` (seconds); full crawl (~20 min) every 30 days or with `python -m magindex.sources.index --full`. The scrape API caches by `count` and ignores the query: never use a round `count`, and check totals.
- Series genres: `series.genres` (comma-separated, so no commas inside a genre), suggested vocabulary in `db.GENRES`.

## Cold start
- At the start of a session, read `HANDOFF.md`, `TASKS.md` and `DECISIONS.md` before exploring the codebase.
