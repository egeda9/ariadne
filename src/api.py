"""ASGI entry point — `uvicorn src.api:app`.

Kept at this path because it is what the tooling and docs already point at. The
application itself is assembled by the factory in `interfaces.http.app`.
"""
from __future__ import annotations

from .interfaces.http import create_app

app = create_app()

__all__ = ["app", "create_app"]
