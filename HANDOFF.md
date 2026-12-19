# Handoff

## Completed (2026-12-19)
- Magazine sorting finished and `! 2 Sort` is empty:
  - 254 EGM duplicates deleted after a full SHA1 check on the Proxmox host (`scripts/egm-hash-2026-12-19.tsv`).
  - For EGM 120 and 128 the larger scans replaced the smaller ones.
  - Leftovers filed with `scripts/batch2.py` and by the user.
  - Every move and delete is logged in `! Magazines/sort-moves.tsv` and `sort-deletes.tsv`.
- Decided to build our own browser-first magazine app; OPDS comes later (see DECISIONS.md).
- App LXC 305 `magazine-index` set up (details in AGENTS.md):
  - Library mounted read-only at `/srv/storage/6tb`.
  - Installed tesseract (eng+nld), Python 3.14 venv, git, bsdtar and sqlite.
  - OCR test: about 1.5 s per page.
- Files: TASKS.md, DECISIONS.md, AGENTS.md (LXC + cold-start rule), `scripts/batch2.py`, `scripts/egm-hash-2026-12-19.tsv`.

## Current State
- No git repo and no README yet; everything is local only.
- The LXC IP 192.168.0.44 comes from DHCP and isn't reserved.
- The vzdump backup of LXC 305 doesn't include the bind-mounted library (by design: only the app and DB get backed up).

## Next Step
1. Create the public GPL-3.0-or-later repo `magazine-index`, with a README.
2. Build the scanner:
   - Walk the library and store series, issue, year, month, a relative path and a partial hash in SQLite.
   - Library roots can be changed in settings.
3. Then the web UI: titles → years → cover grid → page reader (CBZ/CBR via bsdtar, PDF via pypdfium2).
- Needed: TASKS.md, DECISIONS.md, `scripts/title.py` (filename parsing).
- Later: sort `! Guides/` and `! RPG/`.
