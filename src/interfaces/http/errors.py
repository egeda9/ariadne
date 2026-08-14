"""The single mapping from domain error to HTTP status.

Services never raise `HTTPException`. That is what lets the CLI reuse them, and
it keeps status-code policy in one readable table instead of scattered across
twenty handlers.
"""
from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from ...domain.errors import (
    ConflictError,
    DependencyUnavailableError,
    DomainError,
    NotFoundError,
    ValidationError,
)

log = logging.getLogger("graphrag.http")

STATUS = {
    ValidationError: 400,
    NotFoundError: 404,
    ConflictError: 409,
    DependencyUnavailableError: 503,
}


def status_for(exc: DomainError) -> int:
    for error_type, code in STATUS.items():
        if isinstance(exc, error_type):
            return code
    return 500


def install(app: FastAPI) -> None:
    @app.exception_handler(DomainError)
    async def _domain_error(_request: Request, exc: DomainError) -> JSONResponse:
        code = status_for(exc)
        if code >= 500:
            log.exception("unhandled domain error", exc_info=exc)
        return JSONResponse(
            status_code=code,
            content={"detail": exc.message, "kind": type(exc).__name__, **
                     ({"context": exc.detail} if exc.detail else {})},
        )

    @app.exception_handler(Exception)
    async def _unexpected(_request: Request, exc: Exception) -> JSONResponse:
        log.exception("unexpected error", exc_info=exc)
        return JSONResponse(
            status_code=500,
            content={"detail": str(exc) or "internal error", "kind": "InternalError"},
        )
