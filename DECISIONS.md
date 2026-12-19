# Decisions

- 2026-12-19: Build our own magazine web app instead of relying on Komga/Kavita. Browsing and reading in the browser come first; an OPDS 1.2 + PSE feed for reader apps comes later.
- 2026-12-19: Finish sorting `! 2 Sort` before building the database.
- 2026-12-19: The app and its metadata DB live in a new dedicated Proxmox LXC, so they get backed up.
- 2026-12-19: OCR runs on demand: select one or more issues and OCR them. No full-library OCR run.
- 2026-12-19: Guides and RPG books get sorted too and become separate libraries in the app.
- 2026-12-19: Library roots can be changed in settings and the DB only stores relative paths plus content hashes. The collection will move to Google Drive, and the current disk isn't trusted.
- 2026-12-19: The app LXC (305) reaches the library through a read-only bind mount of the 6TB disk, not SMB. The app never writes to the library; metadata lives in its own DB.
