# Handoff

## Completed (2026-12-20)
- RetroMags credit pages still showing as covers: the server thumbs were already correct (no thumb near
  `pages.FILLER_HASHES`), but browsers kept the old ones because `/cover/<id>` is cached for a week.
  Templates now use `cover_url(id)` (`?v=<thumb mtime>`), so a remade thumb gets a new URL
  (`magindex/app.py`, `magindex/templates/*.html`). Deployed and checked in the browser.
- Rescan on LXC 305: 14 moved, 2 missing (user's deletes), 2 new guides (thumbs made).
- Earlier today (see git log): on-demand OCR + LLM summaries (EDGE #6 trial), dedupe (863 identical
  copies + 184 worse scans deleted), high-res cover reads, metadata passes, reader zoom, arrow-key browsing.

## Current State
- 22 tests pass; all of this session's work committed and pushed.
- UNCOMMITTED, not from this session: `magindex/ocr.py` (`LANGS` also maps `dutch` → `nld+eng`) and
  `tests/test_ocr.py` (test for it). Tests pass with it; an OCR CLI run (items 313, 4087) was active on
  LXC 305, probably the Dutch trial. Commit it once that work is confirmed.
- 3 unreadable items still without thumbs (GamePro 073 zip, Ultra Game Players 98 cbr, Prima Guides 2009 zip).
- Google Drive backup resumes with the 03:00 timer run; don't run disk-heavy jobs while it uploads.
- A stopped leftover shell (PID 3826, old disk test) on LXC 305; harmless.

## Next Step
1. Finish the Dutch OCR trial (Power Unlimited, `nld+eng`) and a CBR issue; check the result, then
   commit the `ocr.py` change — `magindex/ocr.py`, `worker/summarize.py`.
2. OCR queue / multi-select so only one OCR runs at a time — `magindex/ocr.py`, `magindex/app.py`.
3. Disk-free work: scheduled incremental scan timer, metadata follow-ups in TASKS.md.
