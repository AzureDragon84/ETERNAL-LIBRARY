#!/usr/bin/env bash
# Boot the lncrawl server, then print the local URL. If bin/cloudflared exists,
# also start a quick tunnel and print its URL.
# Run from a persistent shell (the desktop terminal panel), not a one-shot
# command: both children are long-lived.
#
# Why this is not just a /health poll:
#   A server from an earlier run can keep :8181 while the one started here dies
#   on "address already in use". /health then answers — from old code — and the
#   printed URL points at a process this script did not start. That happened on
#   2026-12-03: a health check passed against a stale server holding the port,
#   and /api/auth/me returned a UUID from the pre-change build. So every success
#   line below is tied to the pid this script started, and the port owner is
#   checked before *and* after startup.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP="$ROOT"
PORT="${PORT:-8181}"
cd "$APP"
export LNCRAWL_DATA_PATH="$APP/.data"
mkdir -p .data logs

# Per-port, so a run on one port can never stop or claim another's server.
SERVER_PID_FILE=".data/server-$PORT.pid"
TUNNEL_PID_FILE=".data/tunnel-$PORT.pid"

stop_pid() {
  local file="$1" pid=""
  [ -f "$file" ] || return 0
  pid="$(cat "$file" 2>/dev/null || true)"
  if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
    kill "$pid" 2>/dev/null || true
    for _ in $(seq 1 20); do kill -0 "$pid" 2>/dev/null || break; sleep 0.25; done
    kill -9 "$pid" 2>/dev/null || true
  fi
  rm -f "$file"
}

describe_pid() {
  local pid="$1" cmd="" cwd=""
  cmd="$(tr '\0' ' ' < "/proc/$pid/cmdline" 2>/dev/null || true)"
  cwd="$(readlink -f "/proc/$pid/cwd" 2>/dev/null || true)"
  if [ -n "$cmd" ]; then
    printf 'pid %s  cwd=%s  %s' "$pid" "${cwd:-?}" "$cmd"
  else
    printf 'pid %s  <gone>' "$pid"
  fi
}

# Alive, from *this* checkout, and actually an lncrawl server. The cwd check
# rules out pid reuse and another chat's checkout on the same VM.
is_our_server() {
  local pid="$1" cmd="" cwd=""
  [ -n "$pid" ] || return 1
  kill -0 "$pid" 2>/dev/null || return 1
  cmd="$(tr '\0' ' ' < "/proc/$pid/cmdline" 2>/dev/null || true)"
  cwd="$(readlink -f "/proc/$pid/cwd" 2>/dev/null || true)"
  [ "$cwd" = "$APP" ] || return 1
  case "$cmd" in
    *"lncrawl server"*) return 0 ;;
    *) return 1 ;;
  esac
}

# The pid listening on $PORT, or empty when no tool can tell us.
listener_pid() {
  local pid=""
  if command -v ss >/dev/null 2>&1; then
    pid="$(ss -ltnpH "sport = :$PORT" 2>/dev/null |
      grep -o 'pid=[0-9]*' | head -1 | cut -d= -f2 || true)"
  fi
  if [ -z "$pid" ] && command -v lsof >/dev/null 2>&1; then
    pid="$(lsof -nP -iTCP:"$PORT" -sTCP:LISTEN -t 2>/dev/null | head -1 || true)"
  fi
  printf '%s' "$pid"
}

# --- 1. the port must belong to us, or be free -----------------------------
stop_pid "$SERVER_PID_FILE"

owner="$(listener_pid)"
if [ -n "$owner" ]; then
  if is_our_server "$owner"; then
    echo "port $PORT was held by a stale server from this checkout; stopping it"
    echo "  $(describe_pid "$owner")"
    kill "$owner" 2>/dev/null || true
    for _ in $(seq 1 40); do kill -0 "$owner" 2>/dev/null || break; sleep 0.25; done
    kill -9 "$owner" 2>/dev/null || true
    sleep 1
  else
    cat >&2 <<MSG
ERROR: port $PORT is already in use by a process this script did not start:
  $(describe_pid "$owner")

Refusing to continue. The server started here would die on "address already in
use" while /health kept answering from that process — old code behind a healthy
port, and a dead link printed as success.

Stop it yourself, then re-run:
  kill $owner          # graceful
  kill -9 $owner       # if it ignores SIGTERM
MSG
    exit 1
  fi

  owner="$(listener_pid)"
  if [ -n "$owner" ]; then
    echo "ERROR: port $PORT is still held by $(describe_pid "$owner") after stopping it." >&2
    exit 1
  fi
fi

# --- 2. start the server and prove it is the process that owns the port -----
nohup .venv/bin/python -m lncrawl server --port "$PORT" > logs/server.log 2>&1 &
SERVER_PID=$!
echo "$SERVER_PID" > "$SERVER_PID_FILE"

for _ in $(seq 1 40); do
  is_our_server "$SERVER_PID" && break
  sleep 0.5
done

if ! is_our_server "$SERVER_PID"; then
  cat >&2 <<MSG
ERROR: the server this run started (pid $SERVER_PID) is not running.
It exited within seconds — a port conflict or a startup error. Last log lines:
MSG
  tail -30 logs/server.log >&2 || true
  exit 1
fi

for _ in $(seq 1 60); do
  if curl -sf -o /dev/null "http://127.0.0.1:$PORT/health"; then break; fi
  is_our_server "$SERVER_PID" || break
  sleep 2
done

if ! curl -sf -o /dev/null "http://127.0.0.1:$PORT/health"; then
  cat >&2 <<MSG
ERROR: pid $SERVER_PID is alive but never answered /health on :$PORT.
Last log lines:
MSG
  tail -30 logs/server.log >&2 || true
  exit 1
fi

listener="$(listener_pid)"
if [ -z "$listener" ]; then
  echo "WARN: /health answered and pid $SERVER_PID is alive, but neither ss nor lsof" >&2
  echo "WARN: could report the listener — port ownership is UNVERIFIED." >&2
elif [ "$listener" != "$SERVER_PID" ]; then
  cat >&2 <<MSG
ERROR: /health answers, but :$PORT is owned by
  $(describe_pid "$listener")
and not by the server this run started (pid $SERVER_PID).
That is old code behind a healthy port; the URL would be a lie.
Stop it with:  kill $listener
Then re-run this script.
MSG
  exit 1
fi

echo "server: http://127.0.0.1:$PORT  (pid $SERVER_PID, owns :$PORT)"

# --- 3. tunnel (optional) --------------------------------------------------
stop_pid "$TUNNEL_PID_FILE"
if [ ! -x "$ROOT/bin/cloudflared" ]; then
  echo "tunnel: skipped (bin/cloudflared is not installed)"
  exit 0
fi

nohup "$ROOT/bin/cloudflared" tunnel --no-autoupdate --url "http://127.0.0.1:$PORT" \
  > logs/tunnel.log 2>&1 &
TUNNEL_PID=$!
echo "$TUNNEL_PID" > "$TUNNEL_PID_FILE"

url=""
for _ in $(seq 1 40); do
  url="$(grep -Eo 'https://[a-z0-9-]+\.trycloudflare\.com' logs/tunnel.log | head -1 || true)"
  [ -n "$url" ] && break
  kill -0 "$TUNNEL_PID" 2>/dev/null || break
  sleep 2
done

if [ -z "$url" ]; then
  echo "ERROR: cloudflared (pid $TUNNEL_PID) never produced a URL. Last log lines:" >&2
  tail -20 logs/tunnel.log >&2
  exit 1
fi
if ! kill -0 "$TUNNEL_PID" 2>/dev/null; then
  echo "ERROR: printed a URL ($url) but cloudflared (pid $TUNNEL_PID) has already exited." >&2
  tail -20 logs/tunnel.log >&2
  exit 1
fi

echo "tunnel: $url  (pid $TUNNEL_PID)"
