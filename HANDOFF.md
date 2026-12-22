# Handoff

## Completed (2026-12-20, evening)
- Scan timer runs hourly (`deploy/magazine-scan.timer`).
- OCR/summary job queue (`magindex/jobs.py`, `job` table):
  - `/jobs` page.
  - Select → OCR / OCR + summary on the series page; buttons on the issue page.
  - `magazine-summary.service` on 192.168.0.42 claims summary jobs.
  - Tested end to end on Arcade Express #13 (OCR 8 s, summary 16 s).
- Books libraries: folder browser (`folder.html`, `_book_card.html`); select/bulk bar shared via `_bulk_form.html` + `static/select.js`.
- Reader buffering: `/api/warm/{id}` pre-renders the whole PDF (154 pages in under 30 s); client prefetches 12 pages ahead.
- Genres:
  - Edit, bulk add/remove, filter chips and sort on the title overview, series hits in search.
  - 257 series pre-filled (`scripts/set_genres.py`).
- Fixed: `.card[hidden]` didn't hide (the title filter never worked).
- OPDS 1.2 + PSE at `/opds` (feeds validated with an XML parser); download button on the issue page.
- Wikipedia details for series with 15+ issues (`scripts/wiki_fill.py`, overrides in `scripts/wiki_map.tsv`).

## Current State
- 29 tests pass. Everything is deployed and pushed.
- OPDS hasn't been tried in a real reader app yet (needs the user's phone/tablet).

- 2026-12-21: 170 OCR jobs are `held` and stay so until the user says otherwise; their 170 summary jobs wait on them. `magazine-summary` is stopped and disabled (claude fallback used too much quota; codex is out until 2027-01-13). Don't re-enable without asking.
- `magazine-vision` (cover reads, codex only) is backing off for the same limit.

- 2026-12-21 (later): the held OCR jobs were released for a one-off summary run through `agy` (Gemini 5-hour limit, window ends 20:54 UTC): transient units `magazine-summary-agy1..3` on 192.168.0.42, which end by themselves (limit or window). Summaries still queued after that wait; don't start another run without asking. `magazine-summary` stays disabled.
- Live job status: header next to Jobs and a panel on `/jobs` (`static/jobstatus.js`, `/api/jobs/status`).

- 2026-12-21 (end): both agy runs are over and no summary worker is running. Gemini gave 71 summaries; the Claude limit only 8 and the user ruled out using it again. 173 summaries stay queued.

- 2026-12-21 (later still): the user chose agy Gemini for the rest. Transient timers `magazine-summary-window1..3` on 192.168.0.42 run at 21:57, 03:00 and 08:05 local (12-21/22), 3 workers each, `gemini-4-neon-high`; they stop on the limit or an empty queue. Transient: a reboot of that host drops them. Check the queue on `/jobs` afterwards.

- 2026-12-22: archive.org availability is live (`magindex/sources/`, `/available/{series_id}`). The library mount in LXC 305 is writable now; the download worker is the next step, see "Downloader" in `TASKS.md`.

- 2026-12-22 (later): `/find` searches the sources for any magazine, on any subject. Next: the download worker, for both `/available` and `/find`.
- 2026-12-22 (evening): `/find` uses a local index of archive.org's magazine collection (`magindex/sources/index.py`, `magazine-source-index.timer`, nightly); `/find/set/{ident}` lists the files inside a multi-issue item.

## Next Step
1. Try `/opds` in a reader app (Panels/Chunky/Mihon). Check that PSE streaming works there.
2. Same-number items that are different magazines (Game Players, PLAY UK/US, …): split them into their own folders. This is a library move: log it in `sort-moves.tsv`.
3. The 13 duplicate issues: prepare a side-by-side comparison for the user to pick from.
