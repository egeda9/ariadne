#!/usr/bin/env python3
"""Phase 3: Claude reads a session and extracts the useful knowledge.

    python extract.py --limit 1          # try one session first (cheap)
    python extract.py --session <id>     # a specific session
    python extract.py --all              # every session

Thin wrapper. The command lives in `src/interfaces/cli` so the HTTP API and the
CLI drive the same use cases — see ARCHITECTURE.md.
"""
from __future__ import annotations

import sys

from src.interfaces.cli import main

if __name__ == "__main__":
    raise SystemExit(main(["extract", *sys.argv[1:]]))
