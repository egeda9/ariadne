"""A second vector index, over the distilled layer (`VectorIndexPort`).

The message index answers "what did I say about X". This one answers "what do I
*know* about X" — the fixes, decisions, how-tos and notes. They are separate
indexes rather than one because the two layers are populated on completely
different schedules: messages arrive in tens of thousands from a transcript
import, knowledge arrives a handful at a time and is worth re-embedding whenever
it is edited.

Deliberately the same shape as `Neo4jVectorIndex`, so the embedding backfill,
its progress reporting and its resumability all work here with no changes.
"""
from __future__ import annotations

from typing import Any, Mapping, Sequence

from ...domain.graph import NodeId, SearchHit
from ...domain.organizations import OrgScope
from .connection import Neo4jConnection

INDEX_NAME = "knowledge_embedding"

OVERFETCH = 4

# What a knowledge item "says", assembled from whichever fields its type has.
# Written out rather than derived because these are the four shapes the loader
# writes, and a silent miss here means an item that is quietly unsearchable.
_TEXT = """
trim(
  coalesce(k.title, '') + ' ' + coalesce(k.content, '') + ' ' +
  coalesce(k.problem, '') + ' ' + coalesce(k.rootCause, '') + ' ' +
  coalesce(k.fix, '') + ' ' +
  coalesce(k.statement, '') + ' ' + coalesce(k.rationale, '') + ' ' +
  coalesce(k.task, '') + ' ' +
  reduce(s = '', x IN coalesce(k.steps, []) | s + ' ' + x) +
  reduce(s = '', x IN coalesce(k.gotchas, []) | s + ' ' + x) +
  reduce(s = '', x IN coalesce(k.alternatives, []) | s + ' ' + x)
)
"""

_PENDING = f"""
MATCH (k:Knowledge)
WHERE k.embedding IS NULL AND k.embedFailed IS NULL AND {{scope}}
WITH k, {_TEXT} AS text
WHERE text <> ''
RETURN elementId(k) AS id, text
LIMIT $limit
"""

_COUNT_PENDING = f"""
MATCH (k:Knowledge)
WHERE k.embedding IS NULL AND k.embedFailed IS NULL AND {{scope}}
WITH k, {_TEXT} AS text
WHERE text <> ''
RETURN count(k) AS n
"""

_COUNT_EMBEDDED = """
MATCH (k:Knowledge) WHERE k.embedding IS NOT NULL AND {scope}
RETURN count(k) AS n
"""

_STORE = """
UNWIND $rows AS r
MATCH (k) WHERE elementId(k) = r.id
SET k.embedding = r.vec, k.embedFailed = NULL
"""

_SEARCH = f"""
CALL db.index.vector.queryNodes($idx, $overfetch, $vec) YIELD node, score
WITH node AS k, score WHERE {{scope}}
RETURN elementId(k) AS id, {_TEXT} AS text, labels(k) AS labels,
       properties(k) AS props, score
ORDER BY score DESC
LIMIT $k
"""


class Neo4jKnowledgeIndex:
    """Vector search over `:Knowledge` (Fix, Decision, Procedure, Note)."""

    def __init__(self, connection: Neo4jConnection, scope: OrgScope):
        self._db = connection
        self._scope = scope

    def ensure_index(self, dimensions: int) -> None:
        with self._db.session() as session:
            session.run(
                f"""
                CREATE VECTOR INDEX {INDEX_NAME} IF NOT EXISTS
                FOR (k:Knowledge) ON (k.embedding)
                OPTIONS {{indexConfig: {{
                  `vector.dimensions`: {int(dimensions)},
                  `vector.similarity_function`: 'cosine'
                }}}}
                """
            )

    def pending(self, limit: int, sessions: int | None = None) -> Sequence[tuple[NodeId, str]]:
        """`sessions` is accepted and ignored: knowledge is not per-session, and
        the port is shared with the message index."""
        query = _PENDING.format(scope=self._scope.predicate("k"))
        with self._db.session() as session:
            return [(r["id"], r["text"])
                    for r in session.run(query, limit=limit, **self._scope.params)]

    def count_pending(self, sessions: int | None = None) -> int:
        query = _COUNT_PENDING.format(scope=self._scope.predicate("k"))
        with self._db.session() as session:
            return session.run(query, **self._scope.params).single()["n"]

    def count_embedded(self) -> int:
        query = _COUNT_EMBEDDED.format(scope=self._scope.predicate("k"))
        with self._db.session() as session:
            return session.run(query, **self._scope.params).single()["n"]

    def store(self, rows: Sequence[Mapping[str, Any]]) -> None:
        with self._db.session() as session:
            session.run(_STORE, rows=list(rows))

    def mark_failed(self, node_id: NodeId) -> None:
        with self._db.session() as session:
            session.run(
                "MATCH (k) WHERE elementId(k) = $id SET k.embedFailed = true", id=node_id
            )

    def search(self, vector: Sequence[float], k: int) -> Sequence[SearchHit]:
        query = _SEARCH.format(scope=self._scope.predicate("k"))
        with self._db.session() as session:
            rows = list(session.run(
                query, idx=INDEX_NAME, vec=list(vector), k=k,
                overfetch=k * OVERFETCH, **self._scope.params,
            ))
        return [
            SearchHit(
                id=row["id"], text=row["text"], role="", score=row["score"],
                labels=tuple(row["labels"]),
                # Drop the vector: it is hundreds of floats the client never uses.
                props={key: value for key, value in dict(row["props"]).items()
                       if key != "embedding"},
            )
            for row in rows
        ]
