"""CLI delivery mechanism — the operator's way into the same use cases.

    python -m src.interfaces.cli <command> [options]

Every command is a thin adapter: parse argv, call a service, print. The root
scripts (`backfill.py`, `reset.py`, …) delegate here so the documented commands
keep working while the logic lives in exactly one place.
"""

from .main import main

__all__ = ["main"]
