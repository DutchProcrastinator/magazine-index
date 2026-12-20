# Handoff

## Completed (2026-12-20)
- RetroMags credit pages still showing as covers: the server thumbs were already correct (no thumb near
  `pages.FILLER_HASHES`), but browsers kept the old ones because `/cover/<id>` is cached for a week.
  Templates now use `cover_url(id)` (`?v=<thumb mtime>`), so a remade thumb gets a new URL
  (`magindex/app.py`, `magindex/templates/*.html`). Deployed and checked in the browser.
- Rescan on LXC 305: 14 moved, 2 missing (user's deletes), 2 new guides (thumbs made).
- Earlier today (see git log): on-demand OCR + LLM summaries (EDGE #6 trial), dedupe (863 identical
  copies + 184 worse scans deleted), high-res cover reads, metadata passes, reader zoom, arrow-key browsing.

## Completed (2026-12-20, OCR trial 2: Dutch + CBR)
- Power Unlimited #58 (id 313, PDF, Dutch) OCR 65 s; GMR #6 (id 4087, CBR) 76 s (first page waits ~9 s
  for RAR extraction). Summaries: 45 and 67 entries in 36 s and 51 s; good overviews.
- Fixed: `series.language` is "Dutch"/"English", not "nl", so Dutch issues used English only. Words
  hyphenated across lines are rejoined ("be-/kijken" is now found). All 4 trial issues re-OCR'd.
- Limit: PU and GMR print review scores as graphics, so their summaries have no scores (EDGE's are
  text). PU #58's Batman & Robin preview was listed as a review.

## Completed (2026-12-20, small-task batch)
- EDGE 066 cbz moved to `EDGE/1998` (Christmas 1998); PC Gamer UK 2011-03 was a 41-page partial of US #211, moved to PC Gamer USA. Both logged in `sort-moves.tsv`.
- PU #500–502 were already marked special (the PU specials folder); gaps page clean.
- `magazine-scan.timer` (daily 13:00) + empty-mount guard in `scan_library`; series page groups specials/annuals/supplements.
- GamePro 073 zip unpacked to two .cbz; UGP 98 solid RAR repacked as .cbz; both have thumbs. Prima Guides 2009.zip is just index lists.
- Waiting on user OK to delete: GamePro 073 .zip, UGP 98 .cbr, PC Gamer #211 (partial).pdf.

## Current State
- 25 tests pass; all committed and pushed.
- Google Drive backup resumes with the 03:00 timer run; don't run disk-heavy jobs while it uploads.

## Next Step
1. OCR queue / multi-select so only one OCR runs at a time — `magindex/ocr.py`, `magindex/app.py`.
2. Review scores (graphics): vision read of the review pages the summary lists, or accept without.
3. Metadata follow-ups in TASKS.md; check the first `magazine-scan` timer run (`journalctl -u magazine-scan`).
