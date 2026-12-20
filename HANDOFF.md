# Handoff

## Completed (2026-12-20, later session: metadata)
- PU: all 351 issues have a year (jaargang → year), months by position; volume from `jaargangen/<n>`.
- CGW: dates for #1–268 (bimonthly vols 1–5 as whole numbers #1–24, monthly from #43); fixed 6 wrong cover-read years.
- PC Gamer UK/USA: ~540 issue numbers (13 issues/year model, checked against "Issue NNN" in PDF text).
- PC Zone (two-digit years in filenames), SCROLL, Nintendo Power 260, NMS 1; auto type for specials/annuals/supplements.
- 306 now-settled cover conflicts dismissed; 541 conflicts left in `/review` (44 PU month ones on purpose).

## In progress: high-res cover reads (user said "run it", 2026-12-20)
- Test: PU #140 and #326 rendered at 1400 px wide read perfectly ("Augustus 2005 · Nummer 08 · Jaargang 13",
  "Juni 2021"); the 360 px thumbs gave wrong dates. The barcode add-on (00805, 02106) also encodes the date.
- Plan: add a high-res mode. App: an endpoint that renders page 0 at ~1400 px (via `pages._pdfium`, low
  priority) and a queue of chosen item ids that ignores existing suggestions. Worker (`worker/cover_vision.py`,
  on .42, `deploy/deploy-vision.sh`): `--hires --ids ...` fetches that image, batch ~2–3 per call, posts the
  results (replace the cover suggestion, or store as source `cover_hi`; then `meta.apply`).
- Targets (~100): PU jaargang 1 and 29–32 (no month), the 44 PU month conflicts, Total 64 (5), other
  no-year regulars, a PU sample to check the position-based months. Then apply the months, check `/review`.

## Completed (2026-12-20)
- Arrow-key browsing: `static/gridnav.js` (cover grids; Enter opens; focus restored on Back; ↓ from the
  filter box), issue page ←/→/Esc/Enter/R (`templates/item.html`), reader continues into the
  previous/next issue after a second ←/→ at either end (`static/reader.js`, `#p=end`; `app.py` reader
  route passes prev/next id + title).
- Reader zoom: buttons, +/−/0, mouse wheel (fit-height) or ctrl+wheel (fit-width), pinch, drag to pan;
  ←/→ pan first when zoomed (`static/reader.js`, `templates/reader.html`, `static/style.css`).
- Versioned static URLs (`asset()` global in `app.py`) so browsers don't run stale JS after a deploy.
- All deployed to LXC 305 and checked in the browser; README/TASKS updated.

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
