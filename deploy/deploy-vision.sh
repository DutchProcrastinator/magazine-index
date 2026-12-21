#!/usr/bin/env bash
# Deploy the cover vision worker (and summarize.py) to the small scripts host (needs homelab-bot's bin/llm.py there).
# Both units are installed but only (re)started if already enabled; start one with
#   ssh root@192.168.0.42 systemctl enable --now magazine-vision   (or magazine-summary)
set -euo pipefail
HOST=${VISION_HOST:-root@192.168.0.42}
cd "$(dirname "$0")/.."
ssh "$HOST" mkdir -p /opt/magazine-vision
scp -q worker/cover_vision.py worker/summarize.py "$HOST:/opt/magazine-vision/"
scp -q deploy/magazine-vision.service deploy/magazine-summary.service "$HOST:/etc/systemd/system/"
ssh "$HOST" 'test -f /opt/homelab-bot/bin/llm.py || echo "warning: /opt/homelab-bot/bin/llm.py missing"
systemctl daemon-reload
for u in magazine-vision magazine-summary; do
  if systemctl is-enabled -q $u 2>/dev/null; then systemctl restart $u; systemctl is-active $u; fi
done'
