"""Driver lifecycle and the single place driver errors become domain errors."""
from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Callable, Iterator

from neo4j import Driver, GraphDatabase, Session
from neo4j.exceptions import ConstraintError, Neo4jError, ServiceUnavailable

from ...domain.errors import ConflictError, DependencyUnavailableError, ValidationError
from ..config import Neo4jSettings


class Neo4jConnection:
    """Owns the driver and hands out sessions.

    Repositories take this rather than a raw driver so retry, error translation
    and (later) tracing are added once. Translating here is what lets services
    catch `ConflictError` without importing the driver's exception tree.
    """

    def __init__(self, settings: Neo4jSettings, driver: Driver | None = None):
        self._settings = settings
        self._driver = driver or GraphDatabase.driver(
            settings.uri, auth=(settings.user, settings.password)
        )

    @property
    def driver(self) -> Driver:
        return self._driver

    def close(self) -> None:
        self._driver.close()

    def verify(self) -> None:
        """Fail fast with a domain error if the database isn't reachable."""
        try:
            self._driver.verify_connectivity()
        except Exception as exc:
            raise DependencyUnavailableError(
                f"Neo4j is not reachable at {self._settings.uri} ({exc})"
            ) from exc

    @contextmanager
    def session(self) -> Iterator[Session]:
        session = self._driver.session()
        try:
            yield session
        except Exception as exc:
            raise translate(exc) from exc
        finally:
            session.close()

    def read(self, work: Callable[..., Any]) -> Any:
        """Run inside a read transaction — the store refuses writes in it."""
        with self.session() as session:
            return session.execute_read(work)


def translate(exc: Exception) -> Exception:
    """Driver exception -> domain error, so upper layers stay driver-agnostic."""
    if isinstance(exc, ConstraintError):
        return ConflictError(str(exc))
    if isinstance(exc, ServiceUnavailable):
        return DependencyUnavailableError(f"Neo4j is not reachable ({exc})")
    if isinstance(exc, Neo4jError):
        code = getattr(exc, "code", "") or ""
        if "ConstraintValidationFailed" in code or "AlreadyExists" in code:
            return ConflictError(str(exc))
        if "Security" in code or "Syntax" in code or "TypeError" in code:
            return ValidationError(str(exc))
    return exc
