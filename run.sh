#!/usr/bin/env bash
cd "$(dirname "$0")" || exit 1
child=0
trap 'kill -TERM "$child" 2>/dev/null; wait "$child"; exit 0' TERM INT
while true; do
  set -a
  # shellcheck source=/dev/null
  [ -f ~/.relay.env ] && . ~/.relay.env
  set +a
  echo "[$(date -u +%FT%TZ)] starting relay (rev $(cat REVISION 2>/dev/null || echo unknown))" >> ~/relay.log
  .venv/bin/python -m app.main >> ~/relay.log 2>&1 &
  child=$!
  wait "$child"
  echo "[$(date -u +%FT%TZ)] relay exited with $?; restarting in 3s" >> ~/relay.log
  sleep 3
done
