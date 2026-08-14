"""FastAPI application factory.

A factory, not a module-level `app`, so tests and alternative entry points can
build an application around a different container without import-time side
effects (in particular: without opening a database connection).
"""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI

from ...container import Container
from . import errors, spa
from .routers import ROUTERS

DESCRIPTION = """
Explore Claude Code history as a graph: provenance (verbatim sessions and
messages) plus a distilled knowledge layer (fixes, decisions, how-tos, notes)
that always links back to its evidence.
"""


def create_app(container: Container | None = None) -> FastAPI:
    container = container or Container()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.container = container
        yield
        container.close()

    app = FastAPI(
        title="GraphRAG explorer",
        description=DESCRIPTION,
        version="2.0.0",
        lifespan=lifespan,
    )
    # Also set eagerly: TestClient and `uvicorn --reload` both touch state before
    # lifespan in some paths, and a missing container is a confusing 500.
    app.state.container = container

    errors.install(app)
    for router in ROUTERS:
        app.include_router(router)
    spa.mount(app, container.settings.web_dist)  # last: it owns the catch-all route
    return app
