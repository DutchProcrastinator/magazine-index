#!/usr/bin/env bash
# Deploy the cover vision worker (and summarize.py) to the small scripts host (needs homelab-bot's bin/llm.py there).
# The summary worker (magazine-summary, queue mode) is always enabled and restarted. The vision unit is
# installed but only (re)started if it is already enabled; start it with
#   ssh root@192.168.0.42 systemctl enable --now magazine-vision
set -euo pipefail
HOST=${VISION_HOST:-root@192.168.0.42}
cd "$(dirname "$0")/.."
ssh "$HOST" mkdir -p /opt/magazine-vision
scp -q worker/cover_vision.py worker/summarize.py "$HOST:/opt/magazine-vision/"
scp -q deploy/magazine-vision.service deploy/magazine-summary.service "$HOST:/etc/systemd/system/"
ssh "$HOST" 'test -f /opt/homelab-bot/bin/llm.py || echo "warning: /opt/homelab-bot/bin/llm.py missing"
systemctl daemon-reload
if systemctl is-enabled -q magazine-vision 2>/dev/null; then systemctl restart magazine-vision; systemctl is-active magazine-vision; fi
systemctl enable -q magazine-summary; systemctl restart magazine-summary; systemctl is-active magazine-summary'
