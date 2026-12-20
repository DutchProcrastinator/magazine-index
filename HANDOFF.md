# Handoff

## Completed (2026-12-20, stale covers + rescan)
- Covers still showed the RetroMags credit page in browsers: all server thumbs were already fixed, but
  `/cover/<id>` is cached for a week. Templates now use `cover_url(id)` (`?v=<thumb mtime>`), so a remade
  thumb gets a new URL. Rescan: 14 moved, 2 missing, 2 new (thumbs made).

## Completed (2026-12-20, OCR + summary trial)
- `magindex/ocr.py`: Tesseract per page (eng, `nld+eng` for Dutch series; 3 single-threaded workers)
  into `page_text` + FTS5 `page_fts`; status in `item_ocr`. "OCR this issue" button on the issue
  page, full text at `/item/<id>/text`, search shows text hits with snippets and opens the reader on the page.
- `worker/summarize.py` on 192.168.0.42 (`/opt/magazine-vision/`): OCR text → codex → `item_summary`
  (overview + contents list with kind/page/score), shown on the issue page.
- Trial: EDGE #6 (id 1601, scanned PDF, 100 pages): OCR 52 s, 258k chars, clean text; summary in
  ~30 s with 28 entries (reviews with scores, some missing or OCR-garbled like "-ive/10"). Button tested
  on EDGE 008 supplement (id 1603, 16 pages).

## Completed (2026-12-20, dedupe)
- Deleted 863 byte-identical copies (69 GB; sampled 16 chunks per pair before deleting): PC Gamer USA/UK
  `YYYY-MM` names (kept `Issue NNN`), Prima Guides Gathering Project 2009 (kept Calibre copies), EGM
  guides in `! Magazines` (kept `! Guides/Strategy Guides (from Magazines)`), `EGM/Sega Force` copies.
- Deleted 184 worse scans of the same issue (31 GB): kept the copy with the highest page resolution among
  those with ≥93% of the max page count, then more pages; 13 unclear groups left (TASKS).
- All logged in `! Magazines/sort-deletes.tsv`; DB rescanned (items flagged missing). Scripts: `scripts/dedupe_*.py`.
- The Guides folder lost 656 files (over the backup's `MAX_DELETE=500`): the backup script now reads a
  one-run override from `/etc/backup-magazines-gdrive.max-delete-once` (set to 1000), removed after a
  run where every folder synced fully. Old script: `/root/backup-magazines-gdrive.bak-20261220-maxdel`.

## Completed (2026-12-20, later session: metadata)
- PU: all 351 issues have a year (jaargang → year), months by position; volume from `jaargangen/<n>`.
- CGW: dates for #1–268 (bimonthly vols 1–5 as whole numbers #1–24, monthly from #43); fixed 6 wrong cover-read years.
- PC Gamer UK/USA: ~540 issue numbers (13 issues/year model, checked against "Issue NNN" in PDF text).
- PC Zone (two-digit years in filenames), SCROLL, Nintendo Power 260, NMS 1; auto type for specials/annuals/supplements.
- 306 now-settled cover conflicts dismissed; 541 conflicts left in `/review` (44 PU month ones on purpose).

## Completed (2026-12-20, high-res cover reads + Nintendo Power)
- `/api/vision/hires/<id>` renders page 0 at 1400 px (`pages.cover_image`; rar streams to the first
  page only); `cover_vision.py --hires --ids/--ids-file` re-reads chosen items (batch 3, ~12 s per call)
  and replaces their cover suggestion (`"hires": true`, model `codex-hires`).
- Ran on 237 items (no year/issue + PU month gaps/conflicts); 235 read, 2 are missing files (410).
  No-issue 162 → 131, PU no-month 31 → 2, PU month conflicts 44 → 0 (high-res confirmed the position
  months; #35/#36 and #58/#59 are swapped, set from the covers by `scripts/apply_hires.py --apply`).
  No-year barely moved (62 → 60): specials and Total 64 just don't print dates.
- Title ("magazine") conflicts no longer apply to specials/annuals/supplements; `/review` 541 → 555
  (new date conflicts from the reads, e.g. Q64 "Display until" dates, PCXL #73).
- Nintendo Power: Flash, Advance, Gaming Super Stars, Gear and Stuff marked special (manual edits), so
  #1–9 aren't dupes any more. The 53 real pairs (#71, #89–168) were deleted outside this session, keeping the
  bigger copy (except #121, #156: near-equal); I logged them in `sort-deletes.tsv`. The Dragon Warrior guide
  moved to `! Guides/Strategy Guides (from Magazines)/`.

## Completed (2026-12-20)
- Arrow-key browsing: `static/gridnav.js` (cover grids; Enter opens; focus restored on Back; ↓ from the
  filter box), issue page ←/→/Esc/Enter/R (`templates/item.html`), reader continues into the
  previous/next issue after a second ←/→ at either end (`static/reader.js`, `#p=end`; `app.py` reader
  route passes prev/next id + title).
- Reader zoom: buttons, +/−/0, mouse wheel (fit-height) or ctrl+wheel (fit-width), pinch, drag to pan;
  ←/→ pan first when zoomed (`static/reader.js`, `templates/reader.html`, `static/style.css`).
- Versioned static URLs (`asset()` global in `app.py`) so browsers don't run stale JS after a deploy.
- All deployed to LXC 305 and checked in the browser; README/TASKS updated.

## Session 2 (2026-12-20)
- Thumbnails done for all libraries (9,208 items; 3 unreadable, see TASKS). Filler first pages
  (RetroMags credit pages, PC Gamer Digital Storm ad) are skipped via dHash (`pages.FILLER_HASHES`).
- Scanner skips GameFAQs archives; JPEG 2000 pages are read and served as JPEG; fixed: identical
  removed files were not all flagged missing.
- Calibre guides unpacked to PDF on the Proxmox host (`scripts/unzip-calibre-guides.py`), zips deleted
  (logged in sort-deletes.tsv); 53 Nintendo Power duplicates deleted (kept .cbz, 130 HQ, 156 May 2002).
- Google Drive backup last run ended with exit 130 (interrupted) at 10:31.

## Current State
- All committed and pushed; 13 tests pass (no tests for the JS features).
- Pinch-zoom not tested on a real touch device.
- Thumbnails job still PAUSED for the Google Drive backup (822 of 9,325 thumbs). User OK'd restarting it next
  session (see Next Step):
  `cd /opt/magazine-index && nohup runuser -u magindex -- env PYTHONUNBUFFERED=1 MAGINDEX_DATA=/var/lib/magazine-index MAGINDEX_CACHE=/var/cache/magazine-index .venv/bin/python -m magindex.scan --thumbs >/tmp/thumbs.log 2>&1 &`
- Google Drive backup: user had the 2026-12-20 run stopped at 10:31 (512 GB uploaded, ~414 GB of
  `! Magazines` left); it resumes with the 03:00 timer run on 2026-12-21. Its 500 GB budget never worked
  (rclone read the bare `--max-transfer` number as KiB); fixed with a `B` suffix, tested on temp
  folders and installed on the host (old copy: `/root/backup-magazines-gdrive.bak-20261220`).
- A stopped leftover shell (PID 3826, old disk test) on LXC 305; harmless, user not asked yet.
- Open question for the user: whole-library OCR vs. on demand; suggested a 20-issue OCR trial first.

## Next Step
1. **User's plan for next session (2026-12-20):** restart the thumbnails job on LXC 305 (user already
   OK'd it; the drive is now on `ntfs3`, see DECISIONS.md, so it should be faster). Note the starting
   rate from `/tmp/thumbs.log` (items/min, ETA), then check every 30 minutes whether the speed holds.
   If it drops back to slow (like the old ~6 MB/s / few thumbs per minute), notify the user
   (pc-bot / Telegram) instead of just logging it.
2. After thumbs: the OCR trial on ~20 issues.
3. Disk-free work meanwhile: Wikipedia details for main series, metadata follow-ups in TASKS.md,
   books libraries (flat grid per folder) — `magindex/app.py`, `templates/index.html`.
