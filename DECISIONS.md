# Decisions

- 2026-12-19: Build our own magazine web app instead of relying on Komga/Kavita. Browsing and reading in the browser come first; an OPDS 1.2 + PSE feed for reader apps comes later.
- 2026-12-19: Finish sorting `! 2 Sort` before building the database.
- 2026-12-19: The app and its metadata DB live in a new dedicated Proxmox LXC, so they get backed up.
- 2026-12-19: OCR runs on demand: select one or more issues and OCR them. No full-library OCR run.
- 2026-12-19: Guides and RPG books get sorted too and become separate libraries in the app.
- 2026-12-19: Library roots can be changed in settings and the DB only stores relative paths plus content hashes. The collection will move to Google Drive, and the current disk isn't trusted.
- 2026-12-19: The app LXC (305) reaches the library through a read-only bind mount of the 6TB disk, not SMB. The app never writes to the library; metadata lives in its own DB.
- 2026-12-19: Stack: Python 3.14, FastAPI with Jinja templates and plain JS, SQLite (WAL). CBZ via zipfile, CBR/CB7 via libarchive-c, PDF via pypdfium2, covers as WebP via Pillow. No JS framework.
- 2026-12-19: CBR/CB7 pages are extracted progressively into an LRU page cache (default 6 GB), because RAR has no fast random access. PDF pages are rendered at 1800 px wide and cached (3 GB).
- 2026-12-19: Reading progress lives in browser localStorage for now (single user). Move it to the DB if more devices need it.
- 2026-12-19: Metadata is layered: manual edit > filename > LLM cover read. The item table keeps effective values (simple queries), recomputed by `meta.apply()`. Setting a field back to its automatic value removes the manual edit.
- 2026-12-19: Cover reading runs on the small scripts host via homelab-bot's `llm.py` (codex first, image input added there), not on LXC 305: the CLI logins already live there. It uses the 360 px thumbnails, so the slow library disk isn't read twice. Fine print is often unreadable at that size and the model then invents dates, so a cover year/month is only used when its quoted printed date contains it; conflicts with filenames go to `/review`, never overwrite.
- 2026-12-19: ComicInfo.xml/PDF metadata not read: scene magazine scans rarely carry it, and reading it would add disk reads on the slow disk.
- 2026-12-19: Items are identified by (library, relpath), with a partial hash (sha1 of size + first/last 64 KiB) to detect moves. Missing files are flagged, never deleted.
- 2026-12-20: The 6TB drive is mounted on the Proxmox host with the kernel `ntfs3` driver instead of `ntfs-3g` (`/etc/fstab`, backup in `/etc/fstab.bak-ntfs3-20261220`). Backup upload went from ~6 to ~21 MB/s. To revert, restore that line, stop LXC 101 and 305, remount.
- 2026-12-20: Power Unlimited's jaargang N is year 1992 + N; months follow the issue's position in the jaargang (11 issues: no August). Cover-read dates for PU proved unreliable (e.g. #140 read as January 2006, its editorial is about summer heat), so they don't override this.
- 2026-12-20: Printed dates/issue numbers from PDF text layers beat 360 px cover reads. Bulk fixes are stored as manual edits through `meta.set_fields` and done by scripts in `scripts/`, so they survive rescans and can be reverted per item.
- 2026-12-20: Item type (special/annual/supplement) is guessed from folder and file names, for the magazine layout only. Title words count only for files without an issue number, since some magazines carry "Guide" or "Codebook" in their name.
