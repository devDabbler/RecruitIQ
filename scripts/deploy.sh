#!/usr/bin/env bash
# RecruitIQ droplet deploy (Phase 4). Run as root ON the droplet:
#
#   /opt/recruitiq/app/scripts/deploy.sh
#
# Idempotent: first run is the deployment, every later run is an update.
# The droplet is shared with a latency-sensitive trading system, so the two
# heavy steps are deliberately fenced: dependency installs run under `nice`,
# and `next build` runs in a systemd scope with its own MemoryMax so a build
# can only OOM itself, never push the neighbor into swap.
set -euo pipefail

APP=/opt/recruitiq/app
ENV_FILE=/etc/recruitiq/env

as_app() { sudo -u recruitiq bash -c "$*"; }

echo "==> git pull"
as_app "git -C $APP pull --ff-only"

echo "==> backend deps"
as_app "cd $APP && nice -n 15 poetry install --no-interaction --sync"

# Scans, photos and screenshots of resumes are read with OCR. It is a system
# package, so this script only reports it: installing software on this shared
# machine is a decision for a person (apt-get install tesseract-ocr).
if ! command -v tesseract >/dev/null 2>&1; then
  echo "    note: tesseract is not installed; scanned and photographed resumes will be refused with a clear message"
fi

echo "==> web deps + build (memory-fenced)"
as_app "cd $APP/web && nice -n 15 npm ci --no-audit --no-fund"
systemd-run --wait --collect --quiet \
  --property=MemoryMax=1200M --property=CPUWeight=50 \
  --uid=recruitiq --gid=recruitiq \
  bash -c "cd $APP/web && NODE_OPTIONS=--max-old-space-size=1024 npx next build"

echo "==> migrations"
as_app "set -a; . $ENV_FILE; set +a; cd $APP/backend && $APP/.venv/bin/alembic upgrade head"

echo "==> install units + nginx config"
install -d -o recruitiq -g recruitiq /opt/recruitiq/logs
cp "$APP"/deploy/recruitiq-api.service "$APP"/deploy/recruitiq-web.service \
   "$APP"/deploy/recruitiq-retention.service "$APP"/deploy/recruitiq-retention.timer /etc/systemd/system/
systemctl daemon-reload
# The retention timer runs only where a window is configured (Track 1 #6).
if grep -Eq "^RETENTION_DAYS=[\"']?[1-9]" "$ENV_FILE"; then
    systemctl enable --now recruitiq-retention.timer >/dev/null 2>&1
    echo "    retention timer: on"
else
    systemctl disable --now recruitiq-retention.timer >/dev/null 2>&1 || true
    echo "    retention timer: off (RETENTION_DAYS unset)"
fi
SITE=/etc/nginx/sites-available/recruitiq.io
if [ ! -f "$SITE" ]; then
    cp "$APP"/deploy/nginx-recruitiq.conf "$SITE"
    ln -sf "$SITE" /etc/nginx/sites-enabled/recruitiq.io
else
    echo "    nginx site exists; not overwriting (certbot manages it). Diff:"
    diff "$SITE" "$APP"/deploy/nginx-recruitiq.conf || true
fi
nginx -t
systemctl reload nginx

echo "==> restart services"
systemctl enable --now recruitiq-api recruitiq-web >/dev/null 2>&1 || true
systemctl restart recruitiq-api
systemctl restart recruitiq-web

echo "==> health checks"
for i in $(seq 1 30); do
    curl -fsS -o /dev/null http://127.0.0.1:8020/health && break
    sleep 2
    [ "$i" = 30 ] && { echo "API health check failed"; journalctl -u recruitiq-api -n 30 --no-pager; exit 1; }
done
echo "    api: ok"
for i in $(seq 1 15); do
    curl -fsS -o /dev/null http://127.0.0.1:3001/ && break
    sleep 2
    [ "$i" = 15 ] && { echo "web health check failed"; journalctl -u recruitiq-web -n 30 --no-pager; exit 1; }
done
echo "    web: ok"

echo "==> deployed $(as_app "git -C $APP rev-parse --short HEAD")"
