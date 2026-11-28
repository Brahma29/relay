#!/usr/bin/env bash
# Usage: scripts/deploy.sh [sprite]  |  scripts/deploy.sh --rollback [sprite]
set -Eeuo pipefail
cd "$(dirname "$0")/.."
export PATH="$HOME/.local/bin:$PATH"

MODE="deploy"
if [[ "${1:-}" == "--rollback" ]]; then MODE="rollback"; shift; fi
SPRITE="${1:-${SPRITE_NAME:-relay-2}}"

log() { printf '→ %s\n' "$*"; }
remote() { sprite exec -s "$SPRITE" --no-stdin -- "$@"; }
upload() {
  for attempt in 1 2 3; do
    sprite file push -s "$SPRITE" "$1" "$2" > /dev/null && return 0
    log "upload failed ($attempt/3), retrying"
    sleep 3
  done
  return 1
}

upload scripts/remote/release.sh /tmp/relay-release.sh

if [[ "$MODE" == "rollback" ]]; then
  log "Rolling back $SPRITE to the previous release"
  remote bash /tmp/relay-release.sh rollback
  exit
fi

SHA="$(git rev-parse --short=7 "${GIT_SHA:-HEAD}")"
git diff --quiet HEAD || log "note: uncommitted changes are not deployed; deploying commit $SHA"
ARTIFACT="$(mktemp -d)/relay-$SHA.tar.gz"
git archive --format=tar.gz -o "$ARTIFACT" "$SHA"

log "Deploying $SHA to $SPRITE ($(du -h "$ARTIFACT" | cut -f1) artifact)"
upload "$ARTIFACT" "/tmp/relay-$SHA.tar.gz"
remote bash /tmp/relay-release.sh deploy "$SHA" "/tmp/relay-$SHA.tar.gz"
log "✅ $SHA is live on $SPRITE"
