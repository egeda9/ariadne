#!/usr/bin/env bash
# One command to boot the whole GraphRAG stack and open the UI:
#   ./start.sh                    start everything; build the client if needed
#   ./start.sh --dev              also run the Vite dev server (hot reload) on :5173
#   ./start.sh --rebuild          force a fresh client build
#   ./start.sh --venv=MODE        auto (default) | in-tree | out-of-tree | /a/path
#
# --venv only matters if you disagree with what auto-detection picked; see
# venv.sh. Idempotent — safe to run repeatedly.
set -euo pipefail
cd "$(dirname "$0")"

# shellcheck source=venv.sh
. ./venv.sh

PORT="${PORT:-8084}"
URL="http://localhost:${PORT}"
DEV=0
REBUILD=0
for arg in "$@"; do
  case "$arg" in
    --dev)     DEV=1 ;;
    --rebuild) REBUILD=1 ;;
    --venv=*)
      value="${arg#--venv=}"
      case "$value" in
        auto|in-tree|out-of-tree) VENV_MODE="$value" ;;
        *) VENV_DIR="$value" ;;   # anything else is taken as a path
      esac
      ;;
    -h|--help) sed -n '2,8p' "$0"; exit 0 ;;
    *) echo "unknown option: $arg" >&2; exit 2 ;;
  esac
done

say() { printf '==> %s\n' "$1"; }

# ----------------------------------------------------------------- virtualenv
# Resolved by venv.sh so this script, ./py and the docs cannot disagree about
# which interpreter belongs to this checkout.
VENV_DIR="$(graphrag_venv_dir .)"
case "$VENV_DIR" in
  ./.venv|.venv) ;;
  *) say "Virtualenv is out of tree: ${VENV_DIR}" ;;
esac
graphrag_ensure_venv "$VENV_DIR" .

# ---------------------------------------------------------------- containers
say "Starting containers (Neo4j + Ollama)…"
docker compose up -d

# Wait on the healthchecks rather than the ports — see the compose file for why.
wait_healthy() {
  local name="$1" tries="${2:-90}"
  printf '    waiting for %s ' "$name"
  for _ in $(seq 1 "$tries"); do
    case "$(docker inspect -f '{{.State.Health.Status}}' "$name" 2>/dev/null || echo missing)" in
      healthy) echo " ready"; return 0 ;;
      missing) echo " not running"; return 1 ;;
    esac
    printf '.'; sleep 1
  done
  echo " timed out"; return 1
}
wait_healthy graphrag-neo4j
wait_healthy graphrag-ollama

say "Ensuring the embedding model (nomic-embed-text)…"
if docker exec graphrag-ollama ollama list 2>/dev/null | grep -q nomic-embed-text; then
  echo "    already present"
else
  docker exec graphrag-ollama ollama pull nomic-embed-text
fi

# -------------------------------------------------------------------- client
if [ ! -d web/node_modules ]; then
  say "Installing client dependencies…"
  # --no-bin-links where .bin shims (symlinks) can't be created; package.json
  # invokes vite/tsc through node, so the missing shims cost us nothing.
  if graphrag_supports_symlinks web; then
    (cd web && npm install)
  else
    (cd web && npm install --no-bin-links)
  fi
fi
if [ "$REBUILD" = 1 ] || [ ! -f web/dist/index.html ]; then
  say "Building the client…"
  (cd web && npm run build)
else
  say "Client already built (--rebuild to force)."
fi

# -------------------------------------------------------------------- server
if ss -ltn 2>/dev/null | grep -q ":${PORT} "; then
  # Only reuse the running API if it is serving *this* checkout. Two copies of
  # the project — or two user accounts — otherwise silently share one server,
  # and the UI then reports the other checkout's transcript paths and data as
  # if they were yours. ss/proc only expose the details for your own processes,
  # so an unidentifiable owner is treated as "not mine".
  existing_pid="$(ss -ltnpH "sport = :${PORT}" 2>/dev/null | grep -o 'pid=[0-9]*' | head -1 | cut -d= -f2 || true)"
  existing_dir=""
  [ -n "${existing_pid}" ] && existing_dir="$(readlink "/proc/${existing_pid}/cwd" 2>/dev/null || true)"
  here="$(pwd -P)"
  if [ -n "${existing_dir}" ] && [ "${existing_dir}" = "${here}" ]; then
    say "API already listening on ${PORT} — reusing it."
  else
    owner="another user"
    [ -n "${existing_pid}" ] && owner="$(ps -o user= -p "${existing_pid}" 2>/dev/null | tr -d ' ' || echo '?')"
    {
      echo "!!  Port ${PORT} already serves a different checkout — refusing to reuse it."
      echo "    owner:   ${owner}"
      echo "    serving: ${existing_dir:-<not visible, process belongs to another user>}"
      echo "    here:    ${here}"
      echo "    Reusing it would show that checkout's transcripts and graph, not this one's."
      echo "    Either stop it (./stop.sh, as its owner) or run beside it: PORT=8085 ./start.sh"
    } >&2
    exit 1
  fi
else
  say "Starting the API on ${PORT}…"
  nohup "$VENV_DIR/bin/uvicorn" src.api:app --host 127.0.0.1 --port "${PORT}" \
        --log-level warning > uvicorn.log 2>&1 &
  for _ in $(seq 1 30); do
    ss -ltn 2>/dev/null | grep -q ":${PORT} " && break
    sleep 0.5
  done
  echo "    logs -> uvicorn.log"
fi

if [ "$DEV" = 1 ]; then
  say "Vite dev server on :5173 (proxies /api to ${PORT}). Ctrl-C stops it; the API keeps running."
  (cd web && npm run dev)
  exit 0
fi

say "Opening ${URL}"
( xdg-open "$URL" >/dev/null 2>&1 || echo "    open manually: ${URL}" ) &

cat <<EOF
==> Ready.
    Explorer       ${URL}
    API reference  ${URL}/docs
    Neo4j browser  http://localhost:7474
EOF
