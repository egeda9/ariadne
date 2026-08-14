"""Neo4j's native vector index (`VectorIndexPort`).

Search and the graph live in one store, so a hit can be walked straight into its
session, project and knowledge without a second system in the loop.

Message quality is applied twice here, for different reasons. `pending` skips
boilerplate so we never spend an embedding on `(Bash completed with no output)`.
`search` filters again at query time, because messages embedded before the rule
existed — or under a looser one — are still in the index.
"""
from __future__ import annotations

from typing import Any, Mapping, Sequence

from ...domain.graph import NodeId, SearchHit
from ...domain.messages import MessageQuality
from ...domain.organizations import OrgScope
from .connection import Neo4jConnection

INDEX_NAME = "message_embedding"

# The vector index returns its k nearest neighbours before any of our filtering,
# so over-fetch and trim — otherwise a query whose top hits are all boilerplate
# comes back short or empty.
OVERFETCH = 4

# Newest sessions first. Embedding is slow enough on CPU that a full history can
# take hours, so a run that is cut short — by `--limit`, by Ctrl-C, by a reboot —
# should have spent its time on the sessions you are most likely to search for.
_RECENT_SESSIONS = """
MATCH (s:Session) WHERE {scope_s}
WITH s ORDER BY s.startedAt DESC LIMIT $sessions
WITH collect(s) AS recent
"""

_PENDING = """
{recent}
MATCH (m:Message)-[:IN_SESSION]->(s:Session)
WHERE m.embedding IS NULL AND m.embedFailed IS NULL AND {scope} AND {quality}
      {restrict}
RETURN elementId(m) AS id, m.text AS text
ORDER BY s.startedAt DESC, m.ts
LIMIT $limit
"""

_COUNT_PENDING = """
{recent}
MATCH (m:Message)-[:IN_SESSION]->(s:Session)
WHERE m.embedding IS NULL AND m.embedFailed IS NULL AND {scope} AND {quality}
      {restrict}
RETURN count(m) AS n
"""

_COUNT_EMBEDDED = """
MATCH (m:Message)
WHERE m.embedding IS NOT NULL AND {scope}
RETURN count(m) AS n
"""

_STORE = """
UNWIND $rows AS r
MATCH (m) WHERE elementId(m) = r.id
SET m.embedding = r.vec
"""

_SEARCH = """
CALL db.index.vector.queryNodes($idx, $overfetch, $vec) YIELD node, score
WITH node, score WHERE {scope} AND {quality}
OPTIONAL MATCH (node)-[:IN_SESSION]->(sess:Session)
RETURN elementId(node) AS id, node.text AS text, node.role AS role, score,
       elementId(sess) AS session_eid, coalesce(sess.displayTitle, sess.title) AS session_title,
       sess.id AS session_id
ORDER BY score DESC
LIMIT $k
"""


class Neo4jVectorIndex:
    def __init__(
        self,
        connection: Neo4jConnection,
        scope: OrgScope,
        quality: MessageQuality | None = None,
        index_name: str = INDEX_NAME,
    ):
        self._db = connection
        self._scope = scope
        self._quality = quality or MessageQuality()
        self._index = index_name

    def ensure_index(self, dimensions: int) -> None:
        with self._db.session() as session:
            session.run(
                f"""
                CREATE VECTOR INDEX {self._index} IF NOT EXISTS
                FOR (m:Message) ON (m.embedding)
                OPTIONS {{ indexConfig: {{
                  `vector.dimensions`: $dim,
                  `vector.similarity_function`: 'cosine'
                }} }}
                """,
                dim=dimensions,
            )

    def _scoped(self, template: str, sessions: int | None) -> str:
        """Fill in the org/quality filters, and the recent-sessions bound if asked."""
        return template.format(
            recent=_RECENT_SESSIONS.format(scope_s=self._scope.predicate("s")) if sessions else "",
            restrict="AND s IN recent" if sessions else "",
            quality=self._quality.predicate("m"),
            scope=self._scope.predicate("m"),
        )

    def pending(self, limit: int, sessions: int | None = None) -> Sequence[tuple[NodeId, str]]:
        params = {"limit": limit, **self._scope.params}
        if sessions:
            params["sessions"] = sessions
        with self._db.session() as session:
            return [(r["id"], r["text"])
                    for r in session.run(self._scoped(_PENDING, sessions), **params)]

    def count_pending(self, sessions: int | None = None) -> int:
        params = dict(self._scope.params)
        if sessions:
            params["sessions"] = sessions
        with self._db.session() as session:
            return session.run(self._scoped(_COUNT_PENDING, sessions), **params).single()["n"]

    def count_embedded(self) -> int:
        query = _COUNT_EMBEDDED.format(scope=self._scope.predicate("m"))
        with self._db.session() as session:
            return session.run(query, **self._scope.params).single()["n"]

    def mark_failed(self, node_id: NodeId) -> None:
        with self._db.session() as session:
            session.run(
                "MATCH (m) WHERE elementId(m) = $id SET m.embedFailed = true", id=node_id
            )

    def store(self, rows: Sequence[Mapping[str, Any]]) -> None:
        with self._db.session() as session:
            session.run(_STORE, rows=list(rows))

    def search(self, vector: Sequence[float], k: int) -> Sequence[SearchHit]:
        query = _SEARCH.format(quality=self._quality.predicate("node"), scope=self._scope.predicate("node"))
        with self._db.session() as session:
            records = list(
                session.run(
                    query,
                    idx=self._index,
                    k=k,
                    overfetch=k * OVERFETCH,
                    vec=list(vector),
                    **self._scope.params,
                )
            )
        return [
            SearchHit(
                id=r["id"], text=r["text"] or "", role=r["role"] or "msg", score=r["score"],
                session_id=r["session_id"], session_node_id=r["session_eid"],
                session_title=r["session_title"],
            )
            for r in records
        ]
