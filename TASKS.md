# Tasks

## Sorting
- [x] Re-run the EGM duplicate hash check, delete confirmed dupes, log them in `sort-deletes.tsv`
- [x] Inspect EGM Issue 120 (Jul 1999) and 128 (Mar 2000), whose sizes differ
- [x] File or delete the ~27 leftovers in `! 2 Sort`

## Backup
- [x] Daily Google Drive sync on the Proxmox host: `rclone-magazines-backup.timer` (03:00) runs `/usr/local/bin/backup-magazines-gdrive` (source: `scripts/backup-magazines-gdrive`). Syncs `! RPG`, `! Guides`, `! Magazines` to `gdrive:Backups/{RPG,Guides,Magazines}`, deleted/replaced files kept in `<folder>-old`, max 500 GB uploaded per run; skips a folder with <5 files and aborts if a sync would delete >500 files (one-run override: a number in `/etc/backup-magazines-gdrive.max-delete-once`). Log: `/var/log/rclone-magazines-backup.log`
- [ ] Check the first full upload finished (~1.1 TB, about 3 days at 500 GB/day): log ends with `exit 0`

## Magazine app
- [x] Repo + README (github.com/DutchProcrastinator/magazine-index)
- [x] Create the LXC: 305 `magazine-index`, 192.168.0.44 (DHCP), 6TB bind-mounted read-only
- [x] Multiple libraries (Magazines, Guides, RPG books), each with a root you can change in settings; DB stores paths relative to the root, so a move (Google Drive via rclone) or a dead disk only means changing the root and rescanning, without losing metadata/OCR
- [x] Scanner: filenames → SQLite (series, issue, year, month, path)
- [x] Web UI: titles → years → cover grid → issue → page reader (CBZ/CBR/PDF)
- [x] Thumbnails for the whole library (2026-12-20, ~0.5 s/item on ntfs3); credit pages (RetroMags) and the PC Gamer opening ad are skipped as covers
- [x] Calibre Strategy Guide Project: 1,922 single-PDF zips unpacked to PDFs, zips deleted; Nintendo Power: 53 duplicate .cbr copies deleted
- [ ] 3 unreadable items: GamePro 073 .zip (holds two .cbz versions), Ultra Game Players 98 .cbr (solid RAR, needs unrar), Prima Guides Gathering Project 2009.zip (bundle)
- [x] PC Gamer duplicates (`PC Gamer YYYY-MM` vs `PC Gamer Issue NNN`), found via identical cover thumbs
- [ ] Investigate slow library disk reads (~6 MB/s, high IO pressure) on the Proxmox host
- [ ] Books libraries (Guides, RPG): per-folder flat grid instead of series/year
- [x] Year for series without dates in filenames (CGW, Power Unlimited) via issue → date table
- [ ] Reserve DHCP lease for 192.168.0.44
- [x] Metadata layer: manual edits survive rescans, series details, item edit form, bulk edit, dates from issue numbers
- [x] Collection gaps page (`/gaps`)
- [x] Wikipedia lookup for series details
- [x] Cover vision worker (`magazine-vision` on 192.168.0.42, codex) + `/review` for conflicts; started 2026-12-19
- [ ] Check the cover run: `/review` conflicts, quality of filled years (PU, CGW); tune prompt/filter if needed
- [ ] Fill series details from Wikipedia for the main series
- [x] Metadata pass 2026-12-20: PU years from jaargang, CGW #1–268 dates, PC Gamer UK/USA issue numbers, PC Zone/SCROLL/NP/NMS dates, auto type (special/annual/supplement) from names
- [ ] Power Unlimited months for jaargang 1 and 29–32 (10 or fewer issues, no month known); 44 PU month conflicts left in `/review`
- [ ] `PC Gamer UK/2011/PC Gamer 2011-03.pdf` prints "Issue 211" (US numbering): probably a misfiled US issue; check and move
- [ ] Power Unlimited jaargang 32 is numbered 500–502: check what these are (gaps page now reports 349–499 missing)
- [x] Nintendo Power Flash/Advance/Gaming Super Stars and Gear and Stuff marked special (their #1–9 no longer count as dupes)
- [x] Nintendo Power: 53 issues (#71, #89–168) existed twice as different scans; the smaller copy of each was deleted (2026-12-20, logged in `sort-deletes.tsv`)
- [x] PC Gamer USA has two copies of many months (`PC Gamer YYYY-MM` and `PC Gamer Issue NNN (...)`): check for duplicates
- [ ] Remaining no-year regulars: Total 64 (5), Sega XS 19, Team Sega Newsletter 6, a few one-offs; Total Gamer (Canada) has no issue numbers
- [x] Derive dates for CGW and Power Unlimited (scripts `fix_dates.py`, `derive_pu_dates.py`, 2026-12-20)
- [x] High-res re-read (page 0 at 1400 px, `--hires`) of items without year/issue and PU month gaps/conflicts (237 items, 2026-12-20)
- [ ] Optional: high-res re-read of the remaining `/review` conflicts
- [x] On-demand OCR: "OCR this issue" button / `python -m magindex.ocr` → Tesseract → FTS5 search with jump-to-page (trial: EDGE #6, 2026-12-20)
- [ ] OCR several issues at once (multi-select / bulk edit) and a queue, so only one OCR runs at a time
- [x] Trial OCR + summary on a Dutch issue (PU #58, `nld+eng`) and a CBR issue (GMR #6), 2026-12-20
- [ ] Review scores: printed as graphics (PU score boxes, GMR grade badges), so OCR and summaries miss them. Option: high-res vision read of the review pages the summary lists
- [ ] OPDS 1.2 + PSE feed
- [x] Per-issue LLM summary from the OCR text (`worker/summarize.py`, trial on EDGE #6)
- [ ] Summaries: trigger from the app (button / queue picked up by the worker) instead of running the worker by hand
- [x] Sort/filter issues on the series page (date, issue, size, pages, added, title; text/year/type filter)
- [x] Title overview shows the cover of the latest regular issue
- [x] Favicon for the web app
- [x] Dedupe 2026-12-20: 863 byte-identical copies and 184 worse scans deleted (`scripts/dedupe_*.py`, logged in sort-deletes.tsv)
- [ ] 13 duplicate issues left where the better scan has fewer pages (GamePro 40/53/75, Ultra Game Players 89/90/100, CGW 232/233, PC Zone 41/65, inCite 9, Electronic Fun 1, EDGE 66): pick by hand
- [ ] Same-number items that are really different magazines: Game Players (Nintendo Guide / PC Entertainment / Sega Guide), PLAY UK vs US, Video Games vs Video Games Player, Dreamcast Magazine vs Dreamcast Monthly, PlayStation Plus vs Pro: split into their own series
- [ ] EDGE 066 cbz sits in `EDGE/1997` labelled Christmas 1997; it is Christmas 1998
- [ ] Scheduled incremental scan (hourly or daily systemd timer on LXC 305) to pick up new, changed, moved and removed files
- [x] Arrow keys to browse magazines: previous/next issue on the issue page and across issue boundaries in the reader, arrow-key navigation in cover grids
- [x] Zoom in the reader (buttons, +/- keys, ctrl+wheel, pinch on touch; pan when zoomed)
- [ ] Reader buffering: when an issue is opened, fetch/extract/render the whole issue ahead in the background (server-side cache + client prefetch of upcoming pages), at lower priority than the page being viewed
- [ ] Genres: assign genres/categories to series (e.g. platform: PC, Nintendo, PlayStation, Sega, Xbox, multi-format, retro/8-bit, Amiga/C64; type: news/reviews, tips & cheats, official console mag, trade/industry), editable in series details and bulk edit; filter and sort by genre on the title overview and search
- [ ] Group specials: show specials, annuals, supplements and one-offs in their own group on the series page (and per year) instead of mixed in with regular issues

## Later
- [ ] Downloader: compare the library against sites like retromags.com, archive.org and the Video Game History Foundation archive (https://archive.gamehistory.org/folder/9a193e8c-67e0-45ff-98d2-a33e85721cc4), Gaming Alexandria magazine sets (https://www.gamingalexandria.com/wp/magazine-sets/) to find missing issues, download them and sort them into the library
  - More candidates (unverified): archive.org "Game and Gamer Magazines" + computer magazine collections, Amiga Magazine Rack (https://amr.abime.net), 8+bit Magazine Rack directory (https://sites.google.com/view/retromagz/northern), oldgamemags.com, Pix's Origin Adventures PC Zone/PC Review scans (https://www.pixsoriginadventures.co.uk/pc-review-scans), Spectrum Computing / RetroPDF, Atarimania
  - Private sources (links not for the public repo): see `SOURCES.local.md` (gitignored)
  - Dutch: no source found yet for Power Unlimited / Computer Idee scans; check VOGONS threads and archive.org
- [ ] Sort `! Guides/` (strategy guides)
- [ ] Sort `! RPG/` books
