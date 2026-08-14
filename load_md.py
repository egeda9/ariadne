#!/usr/bin/env python3
"""Load knowledge from Markdown file(s) as :Note knowledge nodes.

    python load_md.py docs/runbook.md
    python load_md.py docs/*.md          # shell-expands; each is loaded

Thin wrapper. The command lives in `src/interfaces/cli` so the HTTP API and the
CLI drive the same use cases — see ARCHITECTURE.md.
"""
from __future__ import annotations

import sys

from src.interfaces.cli import main

if __name__ == "__main__":
    raise SystemExit(main(["load-md", *sys.argv[1:]]))
