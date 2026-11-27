#!/usr/bin/env bash
cd "$(dirname "$0")"
set -a; [ -f ~/.relay.env ] && . ~/.relay.env; set +a
while true; do
  echo "[$(date -u +%FT%TZ)] starting relay (rev $(cat REVISION 2>/dev/null || echo unknown))" >> ~/relay.log
  .venv/bin/python -m app.main >> ~/relay.log 2>&1
  echo "[$(date -u +%FT%TZ)] relay exited with $?; restarting in 3s" >> ~/relay.log
  sleep 3
done
