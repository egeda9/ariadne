#!/usr/bin/env bash
# Stop what start.sh started.
#   ./stop.sh              stop the API server on $PORT (default 8084)
#   ./stop.sh --all        also stop the Neo4j + Ollama containers
#
# Your graph is never touched here. It lives in Docker volumes, and even --all
# only stops the containers — `docker compose down -v` is what would delete it.
#
# Idempotent — safe to run when nothing is running.
set -euo pipefail
cd "$(dirname "$0")"

PORT="${PORT:-8084}"
ALL=0
for arg in "$@"; do
  case "$arg" in
    --all)     ALL=1 ;;
    -h|--help) sed -n '2,9p' "$0"; exit 0 ;;
    *) echo "unknown option: $arg" >&2; exit 2 ;;
  esac
done

say() { printf '==> %s\n' "$1"; }

# ss only reveals the pid for processes you own, so an empty pid on a port that
# is demonstrably listening means it belongs to somebody else — which is worth
# saying out loud rather than reporting "nothing to stop".
listening() { ss -ltn 2>/dev/null | grep -q ":${PORT} "; }
api_pid()   { ss -ltnpH "sport = :${PORT}" 2>/dev/null | grep -o 'pid=[0-9]*' | head -1 | cut -d= -f2; }

PID="$(api_pid || true)"

if [ -z "${PID}" ]; then
  if listening; then
    say "Port ${PORT} is in use by another user's process — you can't stop it."
    say "Ask them to run ./stop.sh, or start yours elsewhere: PORT=8085 ./start.sh"
    exit 1
  fi
  say "No API running on ${PORT}."
else
  owner="$(ps -o user= -p "${PID}" 2>/dev/null | tr -d ' ' || echo '?')"
  dir="$(readlink "/proc/${PID}/cwd" 2>/dev/null || echo '?')"
  say "Stopping the API on ${PORT} (pid ${PID}, user ${owner}, serving ${dir})…"
  kill "${PID}" 2>/dev/null || { say "Couldn't signal pid ${PID}."; exit 1; }
  for _ in $(seq 1 20); do listening || break; sleep 0.5; done
  if listening; then
    say "Didn't exit on SIGTERM — sending SIGKILL."
    kill -9 "${PID}" 2>/dev/null || true
    sleep 1
  fi
  say "API stopped."
fi

if [ "${ALL}" = 1 ]; then
  say "Stopping containers…"
  docker compose down
  say "Containers stopped. The graph is untouched in its Docker volumes."
fi
