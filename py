#!/usr/bin/env bash
# This checkout's Python, wherever its virtualenv happens to live.
#
#   ./py backfill.py --org myproj
#   ./py -m pytest
#   ./py -m src.interfaces.cli ask --org myproj "why did the load fail"
#
# Exists because the virtualenv is not always at .venv/ — a checkout on exFAT
# cannot host one, so it lives under $HOME instead (see venv.sh). Without a
# wrapper, every documented command would need two versions and the reader would
# have to know which case they are in. With it, there is one command.
#
# Creates the virtualenv on first use. Override the location with VENV_DIR, or
# force a layout with VENV_MODE=in-tree|out-of-tree.
set -euo pipefail
cd "$(dirname "$0")"

# shellcheck source=venv.sh
. ./venv.sh

VENV="$(graphrag_venv_dir .)"
graphrag_ensure_venv "$VENV" . >&2

exec "$VENV/bin/python" "$@"
