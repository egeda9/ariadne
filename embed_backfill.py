#!/usr/bin/env python3
"""Phase 2 backfill: embed every message and build the vector index.

    python embed_backfill.py            # embed all pending messages
    python embed_backfill.py --limit 50 # quick smoke test

Thin wrapper. The command lives in `src/interfaces/cli` so the HTTP API and the
CLI drive the same use cases — see ARCHITECTURE.md.
"""
from __future__ import annotations

import sys

from src.interfaces.cli import main

if __name__ == "__main__":
    raise SystemExit(main(["embed", *sys.argv[1:]]))
