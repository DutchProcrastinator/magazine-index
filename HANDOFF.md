# Handoff

## Completed (2026-12-19)
- Sorting finished earlier the same day (see git history and `sort-moves.tsv` / `sort-deletes.tsv`).
- Repo created: github.com/DutchProcrastinator/magazine-index (public, GPL-3.0-or-later).
- App built and running on LXC 305 at http://192.168.0.44:8080. It's a systemd service
  `magazine-index`, with code in `/opt/magazine-index`, the DB in `/var/lib/magazine-index`
  and the cache in `/var/cache/magazine-index`. It runs as user `magindex`.
  - `magindex/parse.py`: parses series, issue, volume, year and month from paths.
    Tests are in `tests/`.
  - `magindex/scan.py`: incremental scan and move detection by partial hash.
    `--reparse` re-runs the parser, `--thumbs` pregenerates covers.
  - `magindex/pages.py`: CBZ via zipfile. CBR/CB7 via libarchive, extracted progressively
    into the cache. PDF via pypdfium2 (reader requests go ahead of cover renders).
  - `magindex/app.py`: FastAPI and Jinja, with library → series → year grid → issue →
    reader (1/2 pages, fit, keys/click/swipe, progress kept in localStorage). Also title
    search, and Settings for library roots and scans.
- First scan took 67 min: 6104 magazines (265 series), 3027 guides, 194 RPG books.
- Deploy with `deploy/deploy.sh` (rsync, then venv/pip, then systemd).

## Current State
- **The library disk is very slow: ~6 MB/s raw reads and ~70% IO pressure in the LXC.**
  Covers take ~10 s each and PDF pages several seconds. The cause is unknown: it could be
  contention on the Proxmox host (gdrive backup?) or the untrusted disk degrading. Checking
  needs the Proxmox host (ask first).
- Cover pregeneration (`scan --thumbs`) was started in the background on the LXC
  (log: `/tmp/thumbs.log`). At the current speed it needs about a day for ~9300 items.
- Guides/RPG: series = first folder, so Guides has only 5 "series". A per-book view for
  `books` libraries is still to do.
- Magazine parse coverage: 177 items have neither issue nor month (mostly specials).
  CGW and Power Unlimited have no year in their filenames, so they show under "Unknown year".
- No auth (LAN only). The LXC IP comes from DHCP and isn't reserved.

## Next Step
1. Find out why disk reads are slow (Proxmox host: `iostat -x`, rclone/backup processes,
   SMART).
2. Books libraries: a flat cover grid per folder instead of series/year.
3. On-demand OCR → FTS5 search.
