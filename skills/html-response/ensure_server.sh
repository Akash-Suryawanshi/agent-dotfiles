#!/usr/bin/env bash
# html-response · idempotent server starter.
#
# Safe to call every turn:
#   - if our server is already up on port 8081, exits 0 immediately
#   - if the port is held by SOMEONE ELSE, exits 2 with a clear error
#   - otherwise spawns serve.py in the background (detached, nohup, dev/null'd)
#     and waits for it to bind (up to ~4 seconds)
#
# Prints the URL on stdout on success. Errors go to stderr.

set -euo pipefail

SKILL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
STATE_DIR="/tmp/agent-html-response-$(id -u)"
PID_FILE="$STATE_DIR/server.pid"
LOG_FILE="$STATE_DIR/server.log"
HOST="127.0.0.1"
PORT="8081"
URL="http://$HOST:$PORT/"

mkdir -p "$STATE_DIR/responses"

# Reuse a known static viewer on 8081 without replacing its other routes.
# The directory is discovered per machine and is never committed to dotfiles.
if [[ -f "$STATE_DIR/publish-dir" ]]; then
  IFS= read -r PUBLISH_DIR < "$STATE_DIR/publish-dir"
  if [[ "$PUBLISH_DIR" != /* || ! -d "$PUBLISH_DIR" ]]; then
    echo "html-response: publish-dir must name an existing absolute directory." >&2
    exit 1
  fi
  shopt -s nullglob
  pages=("$STATE_DIR"/responses/r-*.html)
  if (( ${#pages[@]} == 0 )); then
    echo "html-response: write a response page before publishing." >&2
    exit 1
  fi
  if [[ "$(cd "$PUBLISH_DIR" && pwd -P)" != "$(cd "$STATE_DIR/responses" && pwd -P)" ]]; then
    cp -- "${pages[@]}" "$PUBLISH_DIR/"
  fi
  latest="${pages[${#pages[@]}-1]}"
  if curl -fsS --max-time 5 "$URL$(basename "$latest")" | cmp -s "$latest" -; then
    echo "$URL"
    exit 0
  fi
  echo "html-response: existing port-8081 viewer did not serve the published page." >&2
  exit 1
fi

# Probe: is something serving our /version endpoint with our JSON shape?
ours_running() {
  local body
  body="$(curl -sS --max-time 1 "http://$HOST:$PORT/version" 2>/dev/null || true)"
  [[ "$body" == *'"latest"'* ]]
}

# Fast path: existing healthy server
if ours_running; then
  echo "$URL"
  exit 0
fi

# Port held by something foreign?
if lsof -nP -iTCP:"$PORT" -sTCP:LISTEN >/dev/null 2>&1; then
  echo "html-response: port $PORT is held by a non-html-response process. Reuse its static serving directory via publish-dir, or resolve the conflict; response URLs must use port 8081." >&2
  lsof -nP -iTCP:"$PORT" -sTCP:LISTEN >&2 || true
  exit 2
fi

# Clean stale PID
if [[ -f "$PID_FILE" ]]; then
  pid="$(cat "$PID_FILE" 2>/dev/null || true)"
  if [[ -n "${pid:-}" ]] && kill -0 "$pid" 2>/dev/null; then
    : # still alive — let the readiness loop confirm
  else
    rm -f "$PID_FILE"
  fi
fi

# Launch detached. nohup + setsid-style trick on macOS = disown + redirects.
nohup python3 "$SKILL_DIR/serve.py" </dev/null >>"$LOG_FILE" 2>&1 &
disown $! || true

# Wait for bind (up to ~4s, polling every 200ms)
for i in $(seq 1 20); do
  if ours_running; then
    echo "$URL"
    exit 0
  fi
  sleep 0.2
done

echo "html-response: server did not bind within 4s — check $LOG_FILE" >&2
tail -n 20 "$LOG_FILE" >&2 || true
exit 1
