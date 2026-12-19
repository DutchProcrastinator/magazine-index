# magazine-index

A small self-hosted web app to browse and read a personal library of PC and video game
magazines (CBZ, CBR, CB7 and PDF), organised by series and year.

## Features
- Several libraries (e.g. magazines, strategy guides, RPG books), each with a root folder you
  can change in Settings.
- The scanner reads series, issue, volume, year and month from folder and file names, like
  `! English/EDGE/1997/EDGE Issue 042 (February 1997).cbz`.
- The database stores only paths relative to the library root, plus a partial content hash.
  So after moving the collection to another disk or a cloud mount, you change the root and
  rescan, and moved files keep their identity.
- Pages: cover grid per series, grouped by year; an issue page; a reader in the browser with
  single or two-page view, fit to height or width, keyboard, click and swipe navigation, and
  reading progress.
- The app never writes to the library. The library can be mounted read-only.

Planned: on-demand OCR (Tesseract) with full-text search in SQLite FTS5, an OPDS 1.2 + PSE
feed for reader apps, and optional per-issue summaries.

## Layout the scanner expects
```
<root>/! English/<Series>/[<year>/]<Series> Issue <n> (<Month> <year>).cbz
<root>/! Dutch/<Series>/...
```
A first folder starting with `!` is the language. The next folder that isn't a year is the
series. Files that don't fit fall back to a title taken from the file name.

## Running
Needs Python 3.12+ and `libarchive` (for CBR/CB7).

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
```

```bash
MAGINDEX_DATA=./data MAGINDEX_CACHE=./cache .venv/bin/python -m magindex.scan
```

```bash
MAGINDEX_DATA=./data MAGINDEX_CACHE=./cache .venv/bin/uvicorn magindex.app:app --port 8080
```

Default library roots are set in `magindex/db.py` on first start; change them under Settings.
After changing the filename parser, run `python -m magindex.scan --reparse`.

`deploy/deploy.sh` installs the app as a systemd service (`deploy/magazine-index.service`)
on a host over SSH.

Environment variables: `MAGINDEX_DATA` (database dir), `MAGINDEX_CACHE` (thumbnails and page
cache), `MAGINDEX_RAW_CACHE_MB` (extracted CBR/CB7 pages, default 6000),
`MAGINDEX_PDF_CACHE_MB` (rendered PDF pages, default 3000).

There is no authentication: run it on a trusted network only.

## License
GPL-3.0-or-later.
