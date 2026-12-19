# Tasks

## Sorting
- [x] Re-run the EGM duplicate hash check, delete confirmed dupes, log them in `sort-deletes.tsv`
- [x] Inspect EGM Issue 120 (Jul 1999) and 128 (Mar 2000), whose sizes differ
- [x] File or delete the ~27 leftovers in `! 2 Sort`

## Backup
- [x] Daily Google Drive sync on the Proxmox host: `rclone-magazines-backup.timer` (03:00) runs `/usr/local/bin/backup-magazines-gdrive` (source: `scripts/backup-magazines-gdrive`). Syncs `! RPG`, `! Guides`, `! Magazines` to `gdrive:Backups/{RPG,Guides,Magazines}`, deleted/replaced files kept in `<folder>-old`, max 500 GB uploaded per run. Log: `/var/log/rclone-magazines-backup.log`
- [ ] Check the first full upload finished (~1.1 TB, about 3 days at 500 GB/day): log ends with `exit 0`

## Magazine app
- [x] Create the LXC: 305 `magazine-index`, 192.168.0.44 (DHCP), 6TB bind-mounted read-only
- [ ] Multiple libraries (Magazines, Guides, RPG books), each with a root you can change in settings; DB stores paths relative to the root, so a move (Google Drive via rclone) or a dead disk only means changing the root and rescanning, without losing metadata/OCR
- [ ] Scanner: filenames → SQLite (series, issue, year, month, path)
- [ ] Web UI: titles → years → cover grid → issue → page reader (CBZ/CBR/PDF)
- [ ] On-demand OCR: select issues → Tesseract → FTS5 search with jump-to-page
- [ ] OPDS 1.2 + PSE feed
- [ ] Optional: per-issue LLM summary

## Later
- [ ] Sort `! Guides/` (strategy guides)
- [ ] Sort `! RPG/` books
