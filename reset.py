#!/usr/bin/env python3
"""Wipe the ENTIRE graph and rebuild it from scratch. DESTRUCTIVE.

    python reset.py                 # interactive double confirmation, then rebuild
    python reset.py --embed         # also rebuild embeddings (slow)
    python reset.py --no-backfill   # wipe + knowledge only
    python reset.py --force         # skip the prompts (automation)

Thin wrapper. The command lives in `src/interfaces/cli` so the HTTP API and the
CLI drive the same use cases — see ARCHITECTURE.md.
"""
from __future__ import annotations

import sys

from src.interfaces.cli import main

if __name__ == "__main__":
    raise SystemExit(main(["reset", *sys.argv[1:]]))
