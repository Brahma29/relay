#!/usr/bin/env bash
# Runs on the Sprite.  release.sh deploy <sha> <artifact.tar.gz>  |  release.sh rollback
set -Eeuo pipefail

APP="$HOME/relay-app"
RELEASES="$APP/releases"
SERVICE="relay"
KEEP_RELEASES=5
HEALTH_URL="http://localhost:8080/healthz"
LOG="$HOME/relay.log"

log() { printf '  [sprite] %s\n' "$*"; }

current_release() { readlink "$APP/current" 2>/dev/null || true; }

switch_to() {
  ln -sfn "$1" "$APP/current.next"
  mv -T "$APP/current.next" "$APP/current"
}

healthy_at() {
  curl -fsS --max-time 3 "$HEALTH_URL" 2>/dev/null | python3 -c '
import json, sys
body = json.load(sys.stdin)
sys.exit(0 if body.get("ok") and body.get("revision") == sys.argv[1] else 1)' "$1" 2>/dev/null
}

wait_healthy() {
  for _ in $(seq 1 40); do
    healthy_at "$1" && return 0
    sleep 3
  done
  return 1
}

ensure_service() {
  local want="$APP/current/run.sh" have
  have="$(sprite-env services get "$SERVICE" 2>/dev/null | python3 -c '
import json, sys
data = json.load(sys.stdin)
data = data[0] if isinstance(data, list) else data
print(data.get("cmd", ""))' 2>/dev/null || true)"
  if [[ "$have" == "$want" ]]; then
    sprite-env services restart "$SERVICE" >/dev/null
  else
    if [[ -n "$have" ]]; then sprite-env services delete "$SERVICE" >/dev/null; fi
    sprite-env services create "$SERVICE" --cmd "$want" --dir "$APP/current" --http-port 8080 --no-stream >/dev/null
  fi
}

restart_and_verify() {
  local sha="$1"
  ensure_service
  if wait_healthy "$sha"; then
    log "healthy: $(curl -s "$HEALTH_URL")"
    return 0
  fi
  return 1
}

prune() {
  local keep_current keep_previous
  keep_current="$(current_release)"
  keep_previous="$(readlink "$APP/previous" 2>/dev/null || true)"
  find "$RELEASES" -mindepth 1 -maxdepth 1 -type d -printf '%T@ %p\n' | sort -rn | cut -d' ' -f2- \
    | tail -n +$((KEEP_RELEASES + 1)) | while read -r dir; do
      if [[ "$dir" != "$keep_current" && "$dir" != "$keep_previous" ]]; then rm -rf "$dir"; fi
    done
}

retire_legacy_layout() {
  if [[ -d "$HOME/relay" && ! -L "$HOME/relay" ]]; then
    rm -rf "$HOME/relay"
    log "removed legacy ~/relay layout"
  fi
  tmux kill-session -t relay 2>/dev/null || true
}

deploy() {
  local sha="$1" artifact="$2" dir="$RELEASES/$1" previous old_previous
  mkdir -p "$RELEASES"
  previous="$(current_release)"
  old_previous="$(readlink "$APP/previous" 2>/dev/null || true)"

  if [[ "$previous" != "$dir" ]]; then
    log "unpacking $sha"
    rm -rf "$dir" && mkdir -p "$dir"
    tar -xzf "$artifact" -C "$dir"
    echo "$sha" > "$dir/REVISION"
    log "installing locked dependencies"
    (cd "$dir" && uv sync --frozen --no-dev --quiet)
    if [[ -n "$previous" ]]; then ln -sfn "$previous" "$APP/previous"; fi
    switch_to "$dir"
  else
    log "$sha is already current; restarting"
  fi
  rm -f "$artifact"

  log "restarting service '$SERVICE'"
  if restart_and_verify "$sha"; then
    retire_legacy_layout
    prune
    log "released $sha"
    return 0
  fi

  log "release $sha is unhealthy; last log lines:"
  tail -n 25 "$LOG" | sed 's/^/    /'
  if [[ -n "$previous" && "$previous" != "$dir" ]]; then
    log "rolling back to $(basename "$previous")"
    switch_to "$previous"
    if [[ -n "$old_previous" ]]; then ln -sfn "$old_previous" "$APP/previous"; else rm -f "$APP/previous"; fi
    if restart_and_verify "$(basename "$previous")"; then log "rollback healthy"; fi
  fi
  return 1
}

rollback() {
  local current previous
  current="$(current_release)"
  previous="$(readlink "$APP/previous" 2>/dev/null || true)"
  [[ -n "$previous" && -d "$previous" ]] || { log "no previous release to roll back to"; return 1; }
  log "rolling back $(basename "$current") → $(basename "$previous")"
  switch_to "$previous"
  ln -sfn "$current" "$APP/previous"
  restart_and_verify "$(basename "$previous")"
}

case "${1:-}" in
  deploy) deploy "$2" "$3" ;;
  rollback) rollback ;;
  *) echo "usage: release.sh deploy <sha> <artifact> | rollback" >&2; exit 2 ;;
esac
