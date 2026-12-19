# Handoff

## Completed (2026-12-19/20)
- Arrow-key browsing and reader zoom, deployed and checked in the browser: `static/gridnav.js` (cover
  grids, focus remembered on Back), item page ←/→/Esc/Enter/R, reader goes into the previous/next issue
  after a second ←/→ at either end (`#p=end`), zoom via buttons, +/−/0, ctrl+wheel, pinch, drag to pan.
  Pinch on a real touch device not tested.
- UI quick wins (`magindex/app.py`, `templates/series.html`, `templates/_issue_card.html`, `base.html`,
  `static/style.css`, `static/favicon.svg`): title overview shows the latest regular issue's cover; series
  page has a filter/sort bar (text, year, type; date/issue/size/pages/added/title, asc/desc; flat grid when
  not sorted by date); SVG favicon (+ `/favicon.ico`). Deployed to LXC 305.
- `scan --thumbs` (`magindex/scan.py`) now logs one line per item with timing, average and ETA.
- Memory: commit and push finished work without asking.

## Current State
- All committed and pushed. 13 tests pass; no tests yet for the sort/filter bar.
- Thumbnails job PAUSED (user's request, 2026-12-20): the Google Drive backup has priority on the disk.
  822 of 9,325 thumbs done. Restart only when the user says so:
  `cd /opt/magazine-index && nohup runuser -u magindex -- env PYTHONUNBUFFERED=1 MAGINDEX_DATA=/var/lib/magazine-index MAGINDEX_CACHE=/var/cache/magazine-index .venv/bin/python -m magindex.scan --thumbs >/tmp/thumbs.log 2>&1 &`
- Before the pause the rate dropped from ~7 s to 180–350 s per CBR; IO pressure stayed ~65% with the
  job stopped, so the backup upload (on the Proxmox host) is the likely load. Not verified (host access
  needs the user's OK each time).
- Cover worker (`magazine-vision` on 192.168.0.42) idles until new thumbs exist.
- A stopped leftover shell (PID 3826, an old disk test) sits on LXC 305; harmless, user not asked yet.
- Open question for the user: OCR the whole library vs. on-demand (estimate 5–8 days CPU on the LXC);
  suggested a 20-issue OCR trial first.

## Next Step
1. Disk-free work while paused: derive dates for CGW and Power Unlimited, Wikipedia details for main
   series (series pages in `magindex/app.py`), or books libraries (flat grid per folder, `magindex/app.py`,
   `templates/index.html`).
2. When the backup is done (`/var/log/rclone-magazines-backup.log` ends with `exit 0`) and the user OKs it,
   restart thumbs, then the OCR trial on ~20 issues.
