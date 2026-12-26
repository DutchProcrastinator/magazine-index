# Tasks

## Sorting
- [x] Re-run the EGM duplicate hash check, delete confirmed dupes, log them in `sort-deletes.tsv`
- [x] Inspect EGM Issue 120 (Jul 1999) and 128 (Mar 2000), whose sizes differ
- [x] File or delete the ~27 leftovers in `! 2 Sort`

## Backup
- [x] Daily Google Drive sync on the Proxmox host: `rclone-magazines-backup.timer` (03:00) runs `/usr/local/bin/backup-magazines-gdrive` (source: `scripts/backup-magazines-gdrive`). Syncs `! RPG`, `! Guides`, `! Magazines` to `gdrive:Backups/{RPG,Guides,Magazines}`, deleted/replaced files kept in `<folder>-old`, max 500 GB uploaded per run; skips a folder with <5 files, no limit on deletes. Log: `/var/log/rclone-magazines-backup.log`
- [x] First full upload finished 2026-12-21 (`exit 0`; `rclone check --size-only` matches all three folders)

## Magazine app
- [x] Repo + README (github.com/DutchProcrastinator/magazine-index)
- [x] Create the LXC: 305 `magazine-index`, 192.168.0.44 (DHCP), 6TB bind-mounted read-only
- [x] Multiple libraries (Magazines, Guides, RPG books), each with a root you can change in settings; DB stores paths relative to the root, so a move (Google Drive via rclone) or a dead disk only means changing the root and rescanning, without losing metadata/OCR
- [x] Scanner: filenames → SQLite (series, issue, year, month, path)
- [x] Web UI: titles → years → cover grid → issue → page reader (CBZ/CBR/PDF)
- [x] Thumbnails for the whole library (2026-12-20, ~0.5 s/item on ntfs3); credit pages (RetroMags) and the PC Gamer opening ad are skipped as covers
- [x] Calibre Strategy Guide Project: 1,922 single-PDF zips unpacked to PDFs, zips deleted; Nintendo Power: 53 duplicate .cbr copies deleted
- [x] 3 unreadable items (2026-12-20): GamePro 073 .zip unpacked to its two .cbz versions (original scan + "Digitally Restored" from layout files, without ads); Ultra Game Players 98 solid RAR repacked as .cbz (via `unrar` on LXC 305); Prima Guides Gathering Project 2009.zip is only the project's index lists, not a guide (left as is)
- [x] Deleted the now-redundant originals (2026-12-20, logged in `sort-deletes.tsv`): `GamePro Issue 073 (August 1995).zip`, `Ultra Game Players Issue 98 (June 1997).cbr`, and `PC Gamer USA/2011/PC Gamer Issue 211 (March 2011) (partial).pdf` (41 of 107 pages)
- [x] PC Gamer duplicates (`PC Gamer YYYY-MM` vs `PC Gamer Issue NNN`), found via identical cover thumbs
- [x] Slow library disk reads: fixed by mounting the 6TB with `ntfs3` instead of `ntfs-3g` (2026-12-20)
- [x] Books libraries (Guides, RPG): folder browser with a flat cover grid per folder, A–Z sections, subtree search; a lone subfolder opens directly; prev/next within the folder
- [x] Year for series without dates in filenames (CGW, Power Unlimited) via issue → date table
- [x] Reserve DHCP lease for 192.168.0.44 (router, user)
- [x] Metadata layer: manual edits survive rescans, series details, item edit form, bulk edit, dates from issue numbers
- [x] Collection gaps page (`/gaps`)
- [x] Wikipedia lookup for series details
- [x] Cover vision worker (`magazine-vision` on 192.168.0.42, codex) + `/review` for conflicts; started 2026-12-19
- [x] `/review` leaves out cover misreads that the neighbouring issues disprove (2026-12-22, `meta.disproved`): 207 of 506 items gone
- [x] `/review` is empty (2026-12-25): 118 covers looked at in high resolution, the rest settled from the text. The filename was right nearly every time; 10 issues corrected (PU #58/#59 were swapped, Analog #1–3 are from 1981, …)
- [x] Fill series details from Wikipedia for the main series (15+ issues: 34 filled, `scripts/wiki_fill.py` + `scripts/wiki_map.tsv`, empty fields only; 18 without a match, e.g. EGM2, Next Level, PSExtreme)
- [ ] Check the pre-filled genres and Wikipedia details for smaller series
- [x] Metadata pass 2026-12-20: PU years from jaargang, CGW #1–268 dates, PC Gamer UK/USA issue numbers, PC Zone/SCROLL/NP/NMS dates, auto type (special/annual/supplement) from names
- [ ] Power Unlimited months for jaargang 1 and 29–32 (10 or fewer issues, no month known)
- [x] `PC Gamer UK/2011/PC Gamer 2011-03.pdf` was a partial copy (41 pages) of US #211 (Future US imprint): moved to `PC Gamer USA/2011/... (partial).pdf`
- [x] Power Unlimited jaargang 32 (#500–502) = the PU specials folder (Outdoor Fun '97, PSP & DS 2005, Games Survival Handboek 2024); marked special, gaps page is clean
- [x] Nintendo Power Flash/Advance/Gaming Super Stars and Gear and Stuff marked special (their #1–9 no longer count as dupes)
- [x] Nintendo Power: 53 issues (#71, #89–168) existed twice as different scans; the smaller copy of each was deleted (2026-12-20, logged in `sort-deletes.tsv`)
- [x] PC Gamer USA has two copies of many months (`PC Gamer YYYY-MM` and `PC Gamer Issue NNN (...)`): check for duplicates
- [x] Dates for 11 undated issues read from their pages (2026-12-22, `scripts/fill_undated.py`)
- [ ] Remaining no-year regulars: Sega XS 19 and Inside EA Sports vol. 2 #2 (no date found in the pages checked); Total Gamer (Canada) has no issue numbers
- [x] Derive dates for CGW and Power Unlimited (scripts `fix_dates.py`, `derive_pu_dates.py`, 2026-12-20)
- [x] High-res re-read (page 0 at 1400 px, `--hires`) of items without year/issue and PU month gaps/conflicts (237 items, 2026-12-20)
- [x] On-demand OCR: "OCR this issue" button / `python -m magindex.ocr` → Tesseract → FTS5 search with jump-to-page (trial: EDGE #6, 2026-12-20)
- [x] OCR queue (`job` table, `magindex/jobs.py`): one OCR at a time in the app; OCR / OCR + summary from the series page selection or the issue page; `/jobs` page with cancel
- [x] Trial OCR + summary on a Dutch issue (PU #58, `nld+eng`) and a CBR issue (GMR #6), 2026-12-20
- [ ] Review scores: printed as graphics (PU score boxes, GMR grade badges), so OCR and summaries miss them. Option: high-res vision read of the review pages the summary lists
- [x] Check whether archive.org already has the OCR text (2026-12-25, random sample of 100 matched issues): 93 have it. 3,677 library issues have a match there; about 3,200 of those have no OCR here yet, so roughly 2,900 have text. About 30% of the unOCRed sample (21 of 70) has the same file size as ours, so probably the same scan (~950 issues). Same file: pages line up 1:1 (8 of 8 compared), quality equal to our Tesseract. Other scan: usually shifted or different pages (3 of 3 EDGE issues), so not usable by page number. Per-page text: `*_hocr_searchtext.txt.gz` + `*_hocr_pageindex.json.gz` (`[text start, text end, …]` per page; 39 of those 70), older ABBYY items only `_djvu.xml`/`_djvu.txt`
- [x] Importer for archive.org's text, only for issues whose file is identical (`python -m magindex.sources.ocr_text`, 2026-12-25). Trial on a DB copy: 6 issues, 8 random pages of each compared with our own OCR, all 48 on the right page
- [x] Take over archive.org's text right after each download (`download.take_text`, 2026-12-25)
- [x] Run the importer for the whole library (2026-12-25): 1,410 issues imported, 212 not usable, 57 failed; the nightly run of 2026-12-26 went through those (56 issues imported, 7 not usable)
- [x] OPDS 1.2 + PSE feed at `/opds` (`magindex/opds.py`), OpenSearch, `/file/{id}` download
- [x] Per-issue LLM summary from the OCR text (`worker/summarize.py`, trial on EDGE #6)
- [x] Summaries from the app: summary jobs claimed by `magazine-summary.service` on 192.168.0.42 (`summarize.py --queue`) once OCR is done
- [x] Sort/filter issues on the series page (date, issue, size, pages, added, title; text/year/type filter)
- [x] Title overview shows the cover of the latest regular issue
- [x] Favicon for the web app
- [x] Dedupe 2026-12-20: 863 byte-identical copies and 184 worse scans deleted (`scripts/dedupe_*.py`, logged in sort-deletes.tsv)
- [ ] 16 duplicate issues to choose on `/duplicates`, which shows the pages each scan lacks (2026-12-25); then run `scripts/apply_duplicates.py`. inCite #9 was no duplicate but another magazine (inCite Video Gaming), moved to its own folder
- [x] Same-number items that are really different magazines (2026-12-22, `scripts/split_series.py`, 66 files moved): Game Players Nintendo Guide / PC Entertainment / Sega Guide, Dreamcast Monthly, Play (UK), PlayStation Plus, PlayStation Solutions and Video Games Player have their own folder and series
- [x] `Video Games/VideoGame Issue 01 (March 1991).cbr` (Portuguese) deleted 2026-12-22, logged in `sort-deletes.tsv`
- [x] Not English or Dutch: `Xtreme PC` (58), `Next Level` (45), `Next Level Extra` (20), `SuperGame` 1 and the Japanese `PlayStation Magazine` 106 deleted 2026-12-22 (125 issues, 11.3 GB, logged in `sort-deletes.tsv`)
- [x] EDGE 066 cbz moved to `EDGE/1998` as Christmas 1998 (still a duplicate of the 1998 PDF, see the 13 duplicates)
- [x] Scheduled incremental scan: `magazine-scan.timer` on LXC 305, hourly (was daily 13:00) (scan + thumbs for new items, ~2 s when nothing changed); a scan that would flag >200 items and >20% of a library missing flags nothing (empty mount guard)
- [x] Arrow keys to browse magazines: previous/next issue on the issue page and across issue boundaries in the reader, arrow-key navigation in cover grids
- [x] Zoom in the reader (buttons, +/- keys, ctrl+wheel, pinch on touch; pan when zoomed)
- [x] Reader buffering: `POST /api/warm/{id}` on open pre-renders the whole PDF at low pdfium priority / starts RAR extraction; client prefetches 12 pages ahead one at a time
- [x] Genres (`series.genres`, vocabulary `db.GENRES`): checkboxes in series details, Select → add/remove genre on the title overview, genre chips filter (in URL hash) + sort, series matches in search; 257 series pre-filled by `scripts/set_genres.py` (first guesses; 7 unknown small ones left empty)
- [x] Group specials: specials, annuals and supplements shown in their own group after the regular issues (per year when sorted by date)

## Downloader
- [x] Report-only first version (2026-12-22): archive.org offers matched against the library, on `/gaps` and `/available/{series_id}`, weekly refresh
- [x] 6TB mount writable for LXC 305 (2026-12-22: `ro=1` removed from `mp0`; backup of the config on the Proxmox host: `/root/305.conf.bak-20261222`). The app and scan services stay read-only through `ProtectSystem=strict`; only the downloader gets `ReadWritePaths`
- [x] Download worker (2026-12-22): `magindex/download.py`, `magazine-download.service`; pick issues on `/available`, progress/cancel/retry on `/jobs`. Logs to `sort-downloads.tsv` (`sort-moves.tsv` isn't writable from the LXC)
- [ ] Issues without a date (e.g. EDGE #184 and up) are filed in the series folder, not a year folder, unless the numbers around them share a year
- [x] "Search for missing issues" on `/gaps` and `/available` (2026-12-25)
- [x] Buttons to download all that a search found, or all that is available (2026-12-25)
- [x] Search across the added sources for any magazine (`/find`, `magindex/sources/find.py`, 2026-12-22): title, year, language and source filters, grouped per title, checked against the library
- [x] Local index of archive.org's magazine collection behind `/find`, nightly update (2026-12-22)
- [x] Sources can be switched on/off in the settings (2026-12-22)
- [x] Browser over the stored listings (`/browse`): genre → magazine → issues (2026-12-22)
- [x] Adult toggle and A–Z list in `/browse`, languages in the settings, auto-delete of issues in other languages (2026-12-25)
- [x] Download from `/find`, item sets and `/browse` (2026-12-22): same queue as `/available`; a title not in the library yet gets its own folder and series
- [x] Neutral prompts in `worker/cover_vision.py` and `worker/summarize.py`, genres for other subjects in `db.GENRES` (2026-12-22; prompts not tried on a model yet, codex is out until 2027-01-13)
- [x] More sources (2026-12-22): World Radio History, VintageApple, Bitsavers, Pix's Origin Adventures (PC Zone, PC Review), MSX Computer Magazine (Dutch), RetroMags (look only)
- [x] World Radio History names checked and fixed (2026-12-22): decade, year and volume folders no longer count as magazines (`scripts/wrh_rename.py`)
- [x] 17 more sites as sources (2026-12-23): merged, deployed, listings imported
- [x] 39 more sites as sources (2026-12-23), see DECISIONS.md
- [ ] Possible further sources: BNA Topics (bnaps.org, stamps, a page per issue), The MagPi (free, behind a page), wtfda.org (VUD, 30 s between requests), Westerheem (awn-archeologie.nl, Dutch, per article), Amiga Magazine Rack (page images only). Not possible: see DECISIONS.md

## Deleting
- [x] Delete issues and whole magazines in the app, with a trash (`/trash`, 2026-12-25)
- [x] 43 folders the LXC could not write to (Guides, RPG, a few in Magazines) made writable on the Proxmox host (2026-12-25, `chmod 777`, list in `/root/magazine-dirs-755-20261225.lst` there). Folders made from the PC seem to get 755 again: deleting in those says "no permission"

## Maintenance
- [ ] Correct the page numbers in the Grok summaries of 2026-12-25/26 from the OCR text (`page_text`; about 1 in 5 is off, mostly by 1 to 6 pages)
- [x] Review findings fixed (2026-12-25): years before 1950, bare years 1900–1959, month names in titles, stale cover/OCR of replaced files, undated issues hiding offers, cut-off downloads, empty delete, Wikipedia host, cross-site writes, job claim by GET, PDF lock in the duplicate reader, one-page issues
- [ ] Remove `summary_next_old` (GET) from `app.py` once the Grok run that started on 2026-12-25 has ended

## Later
- [ ] Downloader: compare the library against sites like retromags.com, archive.org and the Video Game History Foundation archive (https://archive.gamehistory.org/folder/9a193e8c-67e0-45ff-98d2-a33e85721cc4), Gaming Alexandria magazine sets (https://www.gamingalexandria.com/wp/magazine-sets/) to find missing issues, download them and sort them into the library
  - More candidates (unverified): archive.org "Game and Gamer Magazines" + computer magazine collections, Amiga Magazine Rack (https://amr.abime.net), 8+bit Magazine Rack directory (https://sites.google.com/view/retromagz/northern), oldgamemags.com, Pix's Origin Adventures PC Zone/PC Review scans (https://www.pixsoriginadventures.co.uk/pc-review-scans), Spectrum Computing / RetroPDF, Atarimania
  - Private sources (links not for the public repo): see `SOURCES.local.md` (gitignored)
  - Dutch: no source found yet for Power Unlimited / Computer Idee scans; check VOGONS threads and archive.org
- [x] Sort `! Guides/` and `! RPG/` (2026-12-22, `scripts/sort_books.py`): 2,861 files moved, logged in `sort-moves.tsv`
- [x] The 7 guides named `… - Prima (2)` are other editions, not duplicates: named after their platform (2026-12-22)
- [x] 2 real duplicates among the guides (Game Player's Strategy Guide to Game Boy Games Vol. 1 #1 and to Nintendo Games Vol. 2 #3): compared page by page, the smaller, lower-resolution scans deleted (2026-12-26, logged in `sort-deletes.tsv`)
- [ ] Optional: 3 game books the app can't read, convert to EPUB: Doom (Movie Adaptation) `.mobi`, Omega Squad - Odds `.fb2`, The Bard's Tale - Fortress of Frost and Fire `.azw`
- [ ] Optional: `Strategy Guides/Final Fantasy IX - GameFAQs.pdf` is a real PDF but is skipped, because `scan.SKIP_WORDS` leaves out every name with "gamefaqs"
- [x] EPUB support (2026-12-25): 87 game books in the app, with their own reader
- [x] Reading progress on the server, continue reading, read later (2026-12-25)
- [x] Not English or Dutch, deleted (2026-12-25): Game Play 128 #3 and #6 (French), Super Power #21 and #66 (Finnish), Nintendo Fun Vision #30 (German)
