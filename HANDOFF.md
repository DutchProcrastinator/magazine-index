# Handoff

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
- Thumbnails job still PAUSED for the Google Drive backup (822 of 9,325 thumbs). Restart only when the
  user says so:
  `cd /opt/magazine-index && nohup runuser -u magindex -- env PYTHONUNBUFFERED=1 MAGINDEX_DATA=/var/lib/magazine-index MAGINDEX_CACHE=/var/cache/magazine-index .venv/bin/python -m magindex.scan --thumbs >/tmp/thumbs.log 2>&1 &`
- A stopped leftover shell (PID 3826, old disk test) on LXC 305; harmless, user not asked yet.
- Open question for the user: whole-library OCR vs. on demand; suggested a 20-issue OCR trial first.

## Next Step
1. Disk-free work while paused: derive dates for CGW and Power Unlimited, Wikipedia details for main
   series, or books libraries (flat grid per folder) — `magindex/app.py`, `templates/index.html`.
2. When the backup is done (`/var/log/rclone-magazines-backup.log` ends with `exit 0`) and the user OKs
   it, restart thumbs, then the OCR trial on ~20 issues.
