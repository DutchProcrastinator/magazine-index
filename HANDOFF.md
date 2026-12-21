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

## Next Step
1. Try `/opds` in a reader app (Panels/Chunky/Mihon). Check that PSE streaming works there.
2. Same-number items that are different magazines (Game Players, PLAY UK/US, …): split them into their own folders. This is a library move: log it in `sort-moves.tsv`.
3. The 13 duplicate issues: prepare a side-by-side comparison for the user to pick from.
