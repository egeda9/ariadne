"""Ad-hoc Cypher, restricted to reads."""
from __future__ import annotations

import re

from ..domain.errors import ValidationError
from ..domain.graph import GraphFragment
from ..domain.ports import CypherPort
from ..domain.presentation import NodePresenter


class ReadOnlyQuery:
    """Specification: does this query only read?

    Defence in depth, layer one. Layer two is running the query inside a read
    transaction, which the store itself refuses to write in — so a clever
    bypass of this regex still cannot mutate anything.
    """

    _WRITE = re.compile(
        r"\b(create|merge|delete|set|remove|drop|detach|foreach|load\s+csv|call\s+db\.)\b",
        re.IGNORECASE,
    )

    def check(self, query: str) -> str:
        text = (query or "").strip()
        if not text:
            raise ValidationError("empty query")
        if self._WRITE.search(text):
            raise ValidationError(
                "read-only: write clauses (CREATE/MERGE/DELETE/SET/…) are not allowed"
            )
        return text


class CypherService:
    def __init__(self, runner: CypherPort, presenter: NodePresenter,
                 specification: ReadOnlyQuery | None = None):
        self._runner = runner
        self._presenter = presenter
        self._specification = specification or ReadOnlyQuery()

    def run(self, query: str) -> GraphFragment:
        return self._presenter.fragment(self._runner.run_read(self._specification.check(query)))
