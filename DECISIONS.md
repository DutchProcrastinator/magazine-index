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
- 2026-12-19: Items are identified by (library, relpath), with a partial hash (sha1 of size + first/last 64 KiB) to detect moves. Missing files are flagged, never deleted.
