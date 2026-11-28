#!/usr/bin/env bash
# Runs on the Sprite: backs up and clears Relay's database, then restarts the service.
set -Eeuo pipefail

DATA="$HOME/relay-data"
stamp="$(date -u +%Y%m%dT%H%M%SZ)"

sprite-env services stop relay >/dev/null
mkdir -p "$DATA/backups"
for f in "$DATA/relay.db" "$DATA/relay.db-wal" "$DATA/relay.db-shm"; do
  if [[ -f "$f" ]]; then mv "$f" "$DATA/backups/$(basename "$f").$stamp"; fi
done
sprite-env services start relay >/dev/null

for _ in $(seq 1 30); do
  if curl -fsS localhost:8080/healthz 2>/dev/null | python3 -c 'import json,sys; sys.exit(0 if json.load(sys.stdin).get("ok") else 1)' 2>/dev/null; then
    echo "→ Memory wiped (backup suffix .$stamp). Relay is healthy."
    exit 0
  fi
  sleep 2
done
echo "Relay did not come back healthy; check ~/relay.log" >&2
exit 1
