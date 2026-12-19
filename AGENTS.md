# magazine-index

Organise and search a personal library of PC/video game magazines (CBZ/CBR/PDF).

## Library
- Root: `~/mnt/6tb/! Magazines/` (rclone mount of `data1-smb:storage/6tb`; originally `/run/media/user/6TB`).
- Sorted: `! English/<Title>/` (year subfolders for big series: EDGE, PC Gamer UK/USA, GamePro, Game Informer, OXM, OPM, PSM, Tips & Tricks, Next Generation), `! Dutch/`.
- Unsorted pile: `! 2 Sort/`. Strategy guides go to `~/mnt/6tb/! Guides/Strategy Guides (from Magazines)/`.
- Keep only English and Dutch magazines about PCs/games. Non-games items are deleted.

## Rules
- Never overwrite: use `mv -n`/skip existing. Log every move to `! Magazines/sort-moves.tsv` (old<TAB>new).
- rclone mount renames can fail transiently (EIO): retry a few times.
- Log permanent deletes to `! Magazines/sort-deletes.tsv`. Buyer's guides, supplements, catalogs, promo items and non-games may be deleted without asking. Sorting scripts: `scripts/`.
- Confirm before permanent deletes; quarantine first when classification is a judgement call.
- Run Python reading library data with `-I`.

## App host
- LXC 305 `magazine-index`: `ssh root@192.168.0.44`, Ubuntu 26.04, 4 cores, 4 GB RAM. The app and its DB live here and are backed up by vzdump.
- The library is bind-mounted read-only at `/srv/storage/6tb` (host: `/media/External-6TB`, NTFS).
- The DB stores paths relative to library roots that can be changed in settings, so a move to Google Drive or a disk swap means changing the root and rescanning.
- OCR runs on demand for selected issues only.

## Planned stack
- Own web app first (browse/read in the browser), OPDS 1.2 + PSE feed later.
- OCR: Tesseract (on demand) into SQLite FTS5; pages via bsdtar (CBZ/CBR), pypdfium2 (PDF).
- LLM step: one call per issue on whole OCR text, 2-4 sentence summary + specials; trial on ~20 issues first.
- New repos: public, GPL-3.0-or-later, lowercase-dash names.

## Cold start
- At the start of a session, read `HANDOFF.md`, `TASKS.md` and `DECISIONS.md` before exploring the codebase.
