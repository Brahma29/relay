#!/usr/bin/env bash
# Usage: scripts/deploy.sh [sprite-name]
set -euo pipefail
export PATH="$HOME/.local/bin:$PATH"
SPRITE="${1:-${SPRITE_NAME:-relay-2}}"
REV="${GIT_SHA:0:7}"
REV="${REV:-$(git rev-parse --short HEAD 2>/dev/null || echo dev)$(git diff --quiet HEAD 2>/dev/null || echo -dirty)}"
DEST="/home/sprite/relay"
cd "$(dirname "$0")/.."
X() { sprite exec -s "$SPRITE" --no-stdin -- bash -c "$1"; }

STAGE="$DEST.next"
push() {
  for attempt in 1 2 3; do
    sprite file push -s "$SPRITE" "$@" > /dev/null && return 0
    echo "  upload failed (attempt $attempt), retrying…"; sleep 3
  done
  return 1
}

echo "→ Deploying rev $REV to $SPRITE:$DEST"
find . -name __pycache__ -type d -prune -not -path "./.venv/*" -exec rm -rf {} +
X "rm -rf $STAGE && mkdir -p $STAGE $DEST"
for d in app scripts; do
  push -r -p "./$d" "$STAGE/$d"
done
for f in run.sh pyproject.toml uv.lock .python-version; do
  push "./$f" "$STAGE/$f"
done
echo "→ Swapping in the new release"
X "rm -rf $DEST/app $DEST/scripts \
   && mv $STAGE/app $STAGE/scripts $STAGE/run.sh $STAGE/pyproject.toml $STAGE/uv.lock $STAGE/.python-version $DEST/ \
   && rm -rf $STAGE && echo $REV > $DEST/REVISION"

echo "→ Installing locked dependencies (uv sync --frozen --no-dev)"
X "cd $DEST && chmod +x run.sh && uv sync --frozen --no-dev --quiet"

echo "→ Restarting Relay (Sprite service 'relay', auto-started on wake)"
X "tmux kill-session -t relay 2>/dev/null; pkill -f '[a]pp.main' 2>/dev/null; : > ~/relay.log; \
   if sprite-env services get relay >/dev/null 2>&1; then sprite-env services restart relay >/dev/null; \
   else sprite-env services create relay --cmd $DEST/run.sh --dir $DEST --http-port 8080 --no-stream >/dev/null; fi"

echo "→ Health check (GET /healthz until Slack is connected)"
for _ in $(seq 1 30); do
  if X "curl -fsS localhost:8080/healthz 2>/dev/null | grep -q '\"ok\": true'"; then
    X "curl -s localhost:8080/healthz; echo; tail -n 5 ~/relay.log"
    echo "✅ Relay rev $REV is live on $SPRITE"
    exit 0
  fi
  sleep 3
done
echo "❌ Relay did not become healthy within 90s. Last log lines:"
X "tail -n 40 ~/relay.log"
exit 1
