# Handoff

## Completed (2026-12-19, evening)
- Metadata layers in `magindex/meta.py`: manual edit (`item_edit`) > filename > LLM cover read
  (`suggestion`). Columns are added by `db.init()`, and `scan.py` reapplies the layers on moves and `--reparse`.
- UI (`app.py`, templates): item edit form + conflict box, series details, bulk edit (Select),
  "Derive dates from issue numbers", `/gaps`, `/review`, Wikipedia lookup (`magindex/wiki.py`),
  search over cover lines/tags/notes. Tests: `tests/test_meta.py` (13 pass). Deployed to LXC 305.
- Cover vision: `worker/cover_vision.py` runs as `magazine-vision.service` on 192.168.0.42
  (`deploy/deploy-vision.sh`), using codex through `/opt/homelab-bot/bin/llm.py` (`images=` added, pushed
  in homelab-bot). It reads 5 covers per call at ~2.5 s/cover, max 2000/day. A cover year/month is used
  only when the printed date it quotes contains it, since tiny print at 360 px gets invented.
- Also committed: backup script safety guards (`MIN_FILES`, `--max-delete`) and new TASKS entries,
  both made outside this session.

## Current State
- All changes are committed. The thumbnails job (`scan --thumbs`, log `/tmp/thumbs.log`) is still running
  on LXC 305 and sets the cover worker's pace: when it catches up, it waits 15 min.
- The library disk is still slow (~6 MB/s). The cause hasn't been checked (needs the Proxmox host, ask first).
- No auth (LAN only); `/api/vision/result` accepts writes from anyone on the LAN.

## Next Step
1. Check the cover run: open `/review`, spot-check Power Unlimited, and run
   `journalctl -u magazine-vision` on 192.168.0.42. Tune `PROMPT` in `worker/cover_vision.py`
   or `cover_values()` in `magindex/meta.py` if needed.
2. Derive dates for CGW and Power Unlimited on their series pages, and fill Wikipedia details for the main series.
3. After that: books libraries (flat grid per folder, `magindex/app.py`) or on-demand OCR → FTS5.
