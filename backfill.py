#!/usr/bin/env python3
"""Phase 1 backfill: parse every transcript into the provenance graph.

    python backfill.py            # backfill using .env settings
    python backfill.py --dry-run  # parse only, print stats, touch nothing

Thin wrapper. The command lives in `src/interfaces/cli` so the HTTP API and the
CLI drive the same use cases — see ARCHITECTURE.md.
"""
from __future__ import annotations

import sys

from src.interfaces.cli import main

if __name__ == "__main__":
    raise SystemExit(main(["backfill", *sys.argv[1:]]))
