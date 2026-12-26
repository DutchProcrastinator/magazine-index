# magazine-index

A small self-hosted web app to browse and read a personal library of
magazines and books (CBZ, CBR, CB7, PDF and EPUB), organised by series and year.

## Features
- Several libraries (e.g. magazines, strategy guides, RPG books), each with a root folder you
  can change in Settings.
- The scanner reads series, issue, volume, year and month from folder and file names, like
  `! English/EDGE/1997/EDGE Issue 042 (February 1997).cbz`.
- The database stores only paths relative to the library root, plus a partial content hash.
  So after moving the collection to another disk or a cloud mount, you change the root and
  rescan, and moved files keep their identity.
- Pages: title overview with the latest issue's cover; cover grid per series, grouped by year (specials, annuals and supplements in their own group), with
  a filter (text, year, type) and sorting by date, issue number, file size, pages, date added or
  title; an issue page; a reader in the browser with
  single or two-page view, fit to height or width, keyboard, click and swipe navigation, zoom
  (buttons, +/−/0, mouse wheel in fit-height mode or ctrl+wheel, pinch; drag to pan), browsing on into the previous/next issue,
  and reading progress. Arrow keys move through cover grids (Enter opens) and between issues on
  the issue page (Esc back to the series).
- Reading progress on the server, so every device continues where you left off: a Reading page with
  what you are reading, what comes next, a read-later list and what you finished. Progress can be reset there, on the front page and per issue.
- EPUB reader with chapters, text size and dark, sepia and light themes.
- Duplicate scans side by side, with the pages that one has and the other lacks.
- Metadata per issue (issue, volume, year, month, type, cover story, cover lines, tags, notes)
  and per series (publisher, country, frequency, years, description, link). Manual edits
  override the filename values and survive rescans. Bulk edit from the series page (Select,
  shift-click for ranges). The filename parser also reads two-digit years (`(July '97)`),
  volumes from `jaargangen/<n>` folders and `cgw_2.3`-style names, and marks specials,
  annuals and supplements from folder and file names.
- One-off metadata scripts in `scripts/` (run on the app host): `pdftext.py` dumps PDF text
  layers, `fix_dates.py` (CGW, PC Zone, SCROLL, …), `derive_pu_dates.py` (Power Unlimited
  jaargangen), `fix_pcgamer_issues.py` (PC Gamer issue numbers).
- Dates from issue numbers for series without dates in their file names: give one known issue
  and the issues per year, preview, apply.
- Collection gaps: missing and duplicate issue numbers per series (`/gaps`).
- Issues available elsewhere: `python -m magindex.sources` (weekly timer) looks up every title at the outside sources;
  `/gaps` and `/available/<magazine>` list the issues you don't have, with links and download buttons.
  "Download missing" on a magazine's page queues the best copy of each of them at once.
  "Search for missing issues" looks again right away: archive.org live, the smaller sites in their stored listings.
- Text from archive.org: `python -m magindex.sources.ocr_text` (every night, and right after each download from there) takes over the OCR text of issues whose
  file there is identical, which saves reading them here.
- Downloads: issues chosen on those pages, or on `/find` and `/browse`, go into a queue (`/jobs`); a magazine you
  don't have yet gets its own folder; `magazine-download.service` fetches them one at a time,
  checks them and files them in the series' folder. It never overwrites a file and pauses during the nightly backup.
  Finished downloads and jobs leave the lists on `/jobs` after a day; failed ones stay until you retry or remove them.
- Deleting: an issue from its own page or `/jobs`, several with Select, whole magazines from the overview or their page.
  Files move to `.trash` in the library root and can be restored on `/trash`; after 30 days (`MAGINDEX_TRASH_DAYS`,
  0 = never) they are removed for good. The work is done by `magazine-trash.service`; the web app can't write to the library.
- Browse everything other sites list (`/browse`): by genre, then magazine, then issue, marking what the library has.
  All magazines from A to Z too, with a switch for adult content.
- Languages: English and Dutch, others can be added in the settings. Issues in any other language are recognised by
  their text and moved to the trash (can be switched off).
  Each site can be switched on or off in the settings.
- Search other sites for any magazine (`/find`): by title, year and language, grouped per magazine, showing which
  issues you already have. Sources are in `magindex/sources/`.
  Besides archive.org: World Radio History, VintageApple, Bitsavers, Pix's Origin Adventures (PC Zone, PC Review),
  MSX Computer Magazine (Dutch), RetroMags (shown only: downloads there are for members), and 56 more on architecture,
  science fiction, politics, spiritualism, science, trains, gliding, kites, music, weaving, military subjects and computers
  (nine of them Dutch, see `magindex/sources/sites.py`). The listings of these
  smaller sites are kept locally and re-read now and then by `python -m magindex.sources.catalog`.
  archive.org is searched in a local index of its magazine collection (English, Dutch and unlabelled items),
  updated nightly by `python -m magindex.sources.index`; "Search live" asks the site itself.
- Series details from Wikipedia (English or Dutch): pick the article, empty fields are filled
  from its summary and infobox.
- Cover reading by an LLM (`worker/cover_vision.py`): fills cover story, cover lines and
  missing issue/date values. The filename wins on disagreement; differences are listed under
  `/review`. Search also covers cover lines, tags and notes.
- On-demand OCR: "OCR this issue" on the issue page, or Select → OCR on a series page (or
  `python -m magindex.ocr ID ...`), queues OCR jobs that run one at a time (`/jobs`, with live progress there and a short count in the header). OCR runs
  Tesseract on every page (English, or Dutch+English for Dutch series) into SQLite with an FTS5
  index. Search lists matching pages with a snippet and opens the reader on that page; the issue
  page links to the full text.
- Issue summaries from the OCR text by an LLM (`worker/summarize.py`): a short overview plus a
  contents list (reviews with scores, previews, features) linking to their pages. Queue them
  with "OCR + summary" or "Summarize"; the worker picks them up once OCR is done.
- Books libraries (guides, RPG books) are browsed by folder, with a flat cover grid per folder.
- Series genres (platform and type): filter chips and sort on the title overview, bulk add/remove.
- The reader prepares the whole issue in the background (PDF pages pre-rendered, archives
  extracted) and prefetches the next pages.
- OPDS 1.2 catalog with page streaming (PSE) at `/opds` for reader apps (Panels, Chunky, Mihon…);
  originals download from `/file/<id>`.
- The app never writes to the library. The library can be mounted read-only.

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
on a host over SSH, plus `magazine-scan.timer`, an hourly incremental scan with thumbnails for
new items. A scan that would mark more than 200 items and 20% of a library missing marks none
(protects against an empty mount).

Environment variables: `MAGINDEX_DATA` (database dir), `MAGINDEX_CACHE` (thumbnails and page
cache), `MAGINDEX_RAW_CACHE_MB` (extracted CBR/CB7 pages, default 6000),
`MAGINDEX_PDF_CACHE_MB` (rendered PDF pages, default 3000).

### Cover reading worker
`worker/cover_vision.py` (stdlib) pulls covers from the app's `/api/vision/*` endpoints and asks
an LLM CLI to read them, through the `llm()` helper of
[homelab-bot](https://github.com/DutchProcrastinator/homelab-bot) (`bin/llm.py`, codex or claude
with image input). `deploy/deploy-vision.sh` installs it as `magazine-vision.service`. Settings:
`MAGINDEX_URL`, `LLM_DIR`, `VISION_ORDER` (default `codex`), `VISION_BATCH` (5),
`VISION_DAILY_MAX` (2000). `--limit N --random` runs a trial.

High-res re-reads: `cover_vision.py --hires --ids 12,34` (or `--ids-file FILE`) fetches page 0 at
1400 px from `/api/vision/hires/<id>` and replaces the item's thumbnail read; fine print (dates,
"Nummer/Jaargang") is far more reliable this way. `scripts/apply_hires.py [--apply]` then fills
months and settles Power Unlimited dates from those reads.

### Summaries
`worker/summarize.py --queue` runs as `magazine-summary.service` (installed by
`deploy/deploy-vision.sh`, enabled by hand) and claims summary jobs with `POST /api/jobs/summary/next`, polling every
`SUMMARY_POLL` (60) s. `worker/summarize.py ID [ID ...] [--force]` (stdlib, same host and `llm.py` as the cover worker)
fetches an issue's OCR text from `/api/text/<id>` and posts the LLM's JSON summary to
`/api/summary/<id>`. Settings: `MAGINDEX_URL`, `LLM_DIR`, `SUMMARY_ORDER` (default `codex`; comma list, tried in order),
`SUMMARY_TIMEOUT` (900 s), `SUMMARY_BACKOFF` (3600 s: wait when no model answers; a job fails after
3 such tries). OCR runs `MAGINDEX_OCR_WORKERS` (3) single-threaded Tesseract
processes at a time.

There is no authentication: run it on a trusted network only.

## License
GPL-3.0-or-later.
