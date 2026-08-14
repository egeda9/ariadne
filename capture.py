#!/usr/bin/env python3
"""Capture a knowledge document (entities + typed facts) into the graph.

    python capture.py examples/default/pipeline_map.json

Thin wrapper. The command lives in `src/interfaces/cli` so the HTTP API and the
CLI drive the same use cases — see ARCHITECTURE.md.
"""
from __future__ import annotations

import sys

from src.interfaces.cli import main

if __name__ == "__main__":
    raise SystemExit(main(["capture", *sys.argv[1:]]))
