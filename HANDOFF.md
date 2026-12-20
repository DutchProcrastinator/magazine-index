# Handoff

## Completed (2026-12-20)
- Small-task batch:
  - EDGE 066 cbz → `EDGE/1998` (Christmas 1998).
  - PC Gamer UK 2011-03 was a 41-page partial of US #211: moved, then deleted.
  - PU #500–502 confirmed as specials.
- `magazine-scan.timer` on LXC 305 (daily 13:00: scan + thumbs for new items) and an empty-mount
  guard in `scan_library` (`magindex/scan.py`, `deploy/magazine-scan.*`, `deploy/deploy.sh`,
  `tests/test_scan.py`).
- Series page groups specials/annuals/supplements after regular issues
  (`magindex/templates/series.html`, `magindex/app.py` `EXTRA_KINDS`, `static/style.css`).
- Unreadable items fixed:
  - GamePro 073 zip unpacked into an original and a "Digitally Restored" .cbz.
  - UGP 98 solid RAR repacked as .cbz (`unrar` installed on the LXC).
  - Originals deleted with the user's OK and logged in `sort-deletes.tsv`.
  - The Prima Guides 2009 zip holds only index lists and was left as is (its cover keeps failing, harmless).
- Earlier today: OCR + summaries (EDGE #6, PU #58, GMR #6), dedupe, high-res cover reads,
  metadata passes, cover URL versioning, reader zoom, arrow-key browsing.

## Current State
- 25 tests pass; everything is committed, pushed and deployed.
- GamePro #73 and EDGE #66 now each have two versions (still listed as duplicates to pick by hand).
- Google Drive backup resumes with the 03:00 run; don't run disk-heavy jobs while it uploads.

## Next Step
1. OCR queue / multi-select so only one OCR runs at a time: `magindex/ocr.py`, `magindex/app.py`.
2. After 13:00 tomorrow check the first timer run: `journalctl -u magazine-scan` on LXC 305.
