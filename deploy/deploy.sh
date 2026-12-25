#!/usr/bin/env bash
# Deploy to the app LXC: rsync code, install deps, (re)start the service.
set -euo pipefail
HOST=${HOST:-root@192.168.0.44}
cd "$(dirname "$0")/.."
rsync -a --delete --exclude .git --exclude .claude --exclude .venv --exclude __pycache__ --exclude 'scripts/' \
  ./ "$HOST:/opt/magazine-index/"
ssh "$HOST" bash -s <<'REMOTE'
set -euo pipefail
id magindex >/dev/null 2>&1 || useradd --system --home /var/lib/magazine-index --shell /usr/sbin/nologin magindex
cd /opt/magazine-index
[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install -q -r requirements.txt
install -m644 deploy/magazine-index.service deploy/magazine-download.service deploy/magazine-trash.service deploy/magazine-scan.service deploy/magazine-scan.timer \
  deploy/magazine-sources.service deploy/magazine-sources.timer \
  deploy/magazine-source-index.service deploy/magazine-source-index.timer \
  deploy/magazine-source-catalog.service deploy/magazine-source-catalog.timer \
  deploy/magazine-source-ocr.service deploy/magazine-source-ocr.timer /etc/systemd/system/
systemctl daemon-reload
systemctl enable -q magazine-index magazine-download magazine-trash
systemctl enable -q --now magazine-scan.timer magazine-sources.timer magazine-source-index.timer magazine-source-catalog.timer \
  magazine-source-ocr.timer
systemctl restart magazine-index magazine-download magazine-trash
sleep 2
systemctl is-active magazine-index magazine-download magazine-trash
REMOTE
