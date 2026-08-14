"""Regrouping projects by hand.

Implements `ProjectGroupingPort`. Every list this writes is computed by the
domain and arrives as a parameter — the queries here set what they are given
and move relationships, they never decide anything. That is deliberate: sorting
and de-duplicating a list property in Cypher is possible (see `_LOAD_PROJECTS`)
but unreadable, and the decision of *which* paths move is exactly the part worth
unit-testing without a database.
"""
from __future__ import annotations

from typing import Mapping

from ...domain.graph import NodeId
from ...domain.organizations import OrgScope
from ...domain.projects import MergePlan, SplitPlan
from .connection import Neo4jConnection

# The source's sessions are relinked before it is deleted, so no session is ever
# left without a project — not even for the duration of the statement.
_MERGE = """
MATCH (src:Project) WHERE elementId(src) = $source AND {scope_src}
MATCH (dst:Project) WHERE elementId(dst) = $target AND {scope_dst}
SET dst.paths = $paths, dst.pinned = $pinned
WITH src, dst
OPTIONAL MATCH (s:Session)-[r:IN_PROJECT]->(src) WHERE {scope_s}
DELETE r
WITH src, dst, collect(s) AS sessions
FOREACH (s IN sessions | MERGE (s)-[:IN_PROJECT]->(dst))
DETACH DELETE src
RETURN size(sessions) AS moved
"""

# `MERGE` on the new key rather than `CREATE`: the key is free by construction,
# but a retried request should land on the same node instead of failing the
# uniqueness constraint.
_SPLIT = """
MATCH (src:Project) WHERE elementId(src) = $source AND {scope_src}
SET src.paths = $remaining_paths, src.pinned = $remaining_pinned
MERGE (fresh:Project {{key: $key, orgId: $org}})
  ON CREATE SET fresh.name = $name, fresh.paths = [$path], fresh.pinned = [$path]
WITH src, fresh
OPTIONAL MATCH (s:Session)-[r:IN_PROJECT]->(src)
  WHERE {scope_s} AND coalesce(s.cwd, 'unknown') = $path
DELETE r
WITH fresh, collect(s) AS sessions
FOREACH (s IN sessions | MERGE (s)-[:IN_PROJECT]->(fresh))
RETURN elementId(fresh) AS id, size(sessions) AS moved
"""

_PINNED = """
MATCH (p:Project) WHERE {scope} AND p.pinned IS NOT NULL
UNWIND p.pinned AS path
RETURN path, p.key AS key
"""


class Neo4jProjectRepository:
    """Hand-made grouping, scoped to one organization."""

    def __init__(self, connection: Neo4jConnection, scope: OrgScope):
        self._db = connection
        self._scope = scope

    def merge(self, plan: MergePlan) -> int:
        query = _MERGE.format(
            scope_src=self._scope.predicate("src"),
            scope_dst=self._scope.predicate("dst"),
            scope_s=self._scope.predicate("s"),
        )
        with self._db.session() as session:
            record = session.run(
                query,
                source=plan.source, target=plan.target,
                paths=list(plan.paths), pinned=list(plan.pinned),
                **self._scope.params,
            ).single()
        return record["moved"] if record else 0

    def split(self, plan: SplitPlan) -> tuple[NodeId, int]:
        query = _SPLIT.format(
            scope_src=self._scope.predicate("src"),
            scope_s=self._scope.predicate("s"),
        )
        with self._db.session() as session:
            record = session.run(
                query,
                source=plan.source, path=plan.path,
                remaining_paths=list(plan.remaining_paths),
                remaining_pinned=list(plan.remaining_pinned),
                key=plan.key, name=plan.name,
                **self._scope.params,
            ).single()
        if record is None:  # pragma: no cover - the service fetched it first
            return "", 0
        return record["id"], record["moved"]

    def pinned_paths(self) -> Mapping[str, str]:
        query = _PINNED.format(scope=self._scope.predicate("p"))
        with self._db.session() as session:
            return {r["path"]: r["key"] for r in session.run(query, **self._scope.params)}
