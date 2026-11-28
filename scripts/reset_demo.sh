#!/usr/bin/env bash
# Usage: scripts/reset_demo.sh [--yes] [sprite]
# Backs up and clears Relay's memory (database, channel opt-ins, demo clock), then restarts Relay.
set -Eeuo pipefail
cd "$(dirname "$0")/.."
export PATH="$HOME/.local/bin:$PATH"

CONFIRMED="no"
if [[ "${1:-}" == "--yes" ]]; then CONFIRMED="yes"; shift; fi
SPRITE="${1:-${SPRITE_NAME:-relay-2}}"

if [[ "$CONFIRMED" != "yes" ]]; then
  read -r -p "Wipe Relay's memory on $SPRITE? A backup is kept in ~/relay-data/backups. [y/N] " answer
  [[ "$answer" == [yY]* ]] || { echo "Cancelled."; exit 1; }
fi

sprite file push -s "$SPRITE" scripts/remote/reset.sh /tmp/relay-reset.sh > /dev/null
sprite exec -s "$SPRITE" --no-stdin -- bash /tmp/relay-reset.sh
echo "→ Next: in Slack, run /relay enable in the demo channel."
