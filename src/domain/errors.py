"""Domain errors.

Services raise these; they know nothing about HTTP. The HTTP layer owns the
single mapping from error class to status code (`interfaces/http/errors.py`),
so the same use case can be driven from a CLI, a test, or a queue without
dragging `HTTPException` along with it.
"""
from __future__ import annotations


class DomainError(Exception):
    """Base class for every expected, explainable failure."""

    def __init__(self, message: str, *, detail: dict | None = None):
        super().__init__(message)
        self.message = message
        self.detail = detail or {}


class ValidationError(DomainError):
    """The caller asked for something malformed or not allowed."""


class NotFoundError(DomainError):
    """The referenced thing does not exist."""


class ConflictError(DomainError):
    """The write would violate an invariant the store already holds."""


class DependencyUnavailableError(DomainError):
    """A collaborator we don't control (Ollama, a vector index) isn't ready."""


class NotEmbeddedError(DependencyUnavailableError):
    """This organization has no vectors at all, so search matches nothing.

    A distinct class, rather than one more unavailable-dependency message,
    because it is the one failure here with a fix the UI can offer directly —
    and because "no results" and "never indexed" look identical to the user
    while needing completely different actions.
    """
