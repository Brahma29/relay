#!/usr/bin/env bash
# Usage: scripts/deploy.sh [sprite-name]
set -euo pipefail
export PATH="$HOME/.local/bin:$PATH"
SPRITE="${1:-${SPRITE_NAME:-relay}}"
REV="${GIT_SHA:-$(git rev-parse --short HEAD 2>/dev/null || echo dev)}"
DEST="/home/sprite/relay"
cd "$(dirname "$0")/.."
X() { sprite exec -s "$SPRITE" --no-stdin -- bash -c "$1"; }

echo "→ Deploying rev $REV to $SPRITE:$DEST"
find . -name __pycache__ -type d -prune -not -path "./.venv/*" -exec rm -rf {} +
X "mkdir -p $DEST && rm -rf $DEST/app $DEST/scripts $DEST/requirements.txt"
for d in app scripts; do
  sprite file push -s "$SPRITE" -r -p "./$d" "$DEST/$d" > /dev/null
done
for f in run.sh pyproject.toml uv.lock .python-version; do
  sprite file push -s "$SPRITE" "./$f" "$DEST/$f" > /dev/null
done
X "echo $REV > $DEST/REVISION"

echo "→ Installing locked dependencies (uv sync --frozen --no-dev)"
X "cd $DEST && chmod +x run.sh && uv sync --frozen --no-dev --quiet"

echo "→ Restarting Relay (tmux session 'relay')"
X "tmux kill-session -t relay 2>/dev/null; pkill -f '[a]pp.main' 2>/dev/null; : > ~/relay.log; \
   cd $DEST && tmux new-session -d -s relay ./run.sh"

echo "→ Health check (waiting for Slack connection)"
for _ in $(seq 1 30); do
  if X "grep -q 'Bolt app is running' ~/relay.log"; then
    X "tail -n 8 ~/relay.log"
    echo "✅ Relay rev $REV is live on $SPRITE"
    exit 0
  fi
  sleep 3
done
echo "❌ Relay did not come up within 90s. Last log lines:"
X "tail -n 40 ~/relay.log"
exit 1
