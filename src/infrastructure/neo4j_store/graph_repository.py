"""Reads, targeted writes and ad-hoc Cypher against Neo4j.

Implements `GraphReadPort`, `GraphWritePort` and `CypherPort`. One class
implements three ports because one connection backs them; consumers still depend
only on the narrow port they need.

**Every query here is org-scoped.** The scope arrives at construction, not per
call, so a query without a tenancy filter is not something you can forget to
write — there is no unscoped repository to write it in. `run_read` is the one
exception and is handled explicitly; see its docstring.
"""
from __future__ import annotations

from typing import Any, Mapping, Sequence

from neo4j.graph import Node, Path, Relationship

from ...domain.categories import CategoryChange, Relabel, SetProperty
from ...domain.errors import NotFoundError
from ...domain.graph import (
    GraphEdge,
    GraphFragment,
    GraphNode,
    NodeId,
    SessionOverview,
    SubgraphSpec,
)
from ...domain.messages import MessageQuality
from ...domain.organizations import ORG_PROP, OrgScope
from ...domain.projects import project_name
from .connection import Neo4jConnection

_SEED = """
MATCH (p:Project)<-[:IN_PROJECT]-(sess:Session)
WHERE {scope_p} AND {scope_s}
RETURN elementId(p) AS id, labels(p) AS labels, properties(p) AS props,
       count(sess) AS sessions
ORDER BY sessions DESC
"""

# `pri` orders neighbours so the distilled layer surfaces before raw messages,
# and `quality` keeps tool-result boilerplate off the canvas entirely.
_NEIGHBOURS = """
MATCH (n)-[r]-(m) WHERE elementId(n) = $id AND {scope_n} AND {scope_m} AND {quality}
RETURN elementId(startNode(r)) AS source, elementId(endNode(r)) AS target,
       type(r) AS type, r.status AS status,
       elementId(m) AS mid, labels(m) AS mlabels, properties(m) AS mprops,
       {pri} AS pri
ORDER BY pri
LIMIT $limit
"""

_FETCH = """
MATCH (n) WHERE elementId(n) = $id AND {scope}
OPTIONAL MATCH (n)-[r]-()
RETURN labels(n) AS labels, properties(n) AS props, count(r) AS degree
"""

_DISTINCT = """
MATCH (n:{label})
WHERE n.{prop} IS NOT NULL AND n.{prop} <> '' AND {scope}
RETURN DISTINCT n.{prop} AS value ORDER BY value
"""

_RELABEL = """
MATCH (n) WHERE elementId(n) = $id AND {scope}
CALL apoc.create.removeLabels([n], [$old]) YIELD node AS a
CALL apoc.create.addLabels([a], [$new]) YIELD node AS b
SET b += $props
RETURN elementId(b) AS id, labels(b) AS labels, properties(b) AS props
"""

_SET_PROPS = """
MATCH (n) WHERE elementId(n) = $id AND {scope}
SET n += $props
RETURN elementId(n) AS id, labels(n) AS labels, properties(n) AS props
"""

# Batched so a large graph doesn't blow the heap in a single transaction.
# Scoped: a reset clears the active organization, never the whole database.
_WIPE = "MATCH (n) WHERE {scope} CALL (n) {{ DETACH DELETE n }} IN TRANSACTIONS OF 1000 ROWS"

_COUNT_NODES = "MATCH (n) WHERE {scope} RETURN count(n) AS c"
_COUNT_RELS = "MATCH (a)-[r]->(b) WHERE {scope_a} AND {scope_b} RETURN count(r) AS c"


def _node(record_id: str, labels: Sequence[str], props: Mapping[str, Any], **extra) -> GraphNode:
    return GraphNode(id=record_id, labels=tuple(labels), props=dict(props), **extra)


class Neo4jGraphRepository:
    def __init__(self, connection: Neo4jConnection, priority_case: str,
                 scope: OrgScope, quality: MessageQuality | None = None,
                 *, renamed_predicate: str = "false",
                 node_limit: int = 500, row_limit: int = 200):
        self._db = connection
        self._priority_case = priority_case
        self._renamed_predicate = renamed_predicate
        self._scope = scope
        self._quality = quality or MessageQuality()
        self._node_limit = node_limit
        self._row_limit = row_limit

    def _run(self, session, query: str, **params):
        """Every call goes through here so the scope parameter cannot be omitted."""
        return session.run(query, **params, **self._scope.params)

    # ---------------------------------------------------------------- reads
    def seed(self) -> GraphFragment:
        with self._db.session() as session:
            nodes = []
            for r in self._run(session, _SEED.format(
                scope_p=self._scope.predicate("p"), scope_s=self._scope.predicate("sess")
            )):
                props = dict(r["props"]) | {"sessions": r["sessions"]}
                nodes.append(_node(r["id"], r["labels"], props))
        return GraphFragment.of(nodes)

    def neighbours(self, node_id: NodeId, limit: int) -> GraphFragment:
        query = _NEIGHBOURS.format(
            pri=self._priority_case,
            quality=self._quality.applies_to("m"),
            scope_n=self._scope.predicate("n"),
            scope_m=self._scope.predicate("m"),
        )
        with self._db.session() as session:
            records = list(self._run(session, query, id=node_id, limit=limit))
        nodes = [_node(r["mid"], r["mlabels"], r["mprops"]) for r in records]
        edges = [GraphEdge(r["source"], r["target"], r["type"], r["status"]) for r in records]
        return GraphFragment.of(nodes, edges)

    def fetch(self, node_id: NodeId) -> GraphNode | None:
        with self._db.session() as session:
            record = self._run(
                session, _FETCH.format(scope=self._scope.predicate("n")), id=node_id
            ).single()
        if record is None:
            return None
        return _node(node_id, record["labels"], record["props"], degree=record["degree"])

    def subgraph(self, spec: SubgraphSpec) -> GraphFragment:
        with self._db.session() as session:
            nodes = [
                _node(r["id"], r["labels"], r["props"])
                for r in self._run(
                    session,
                    f"MATCH (n) WHERE {spec.node} AND {self._scope.predicate('n')} "
                    "RETURN elementId(n) AS id, labels(n) AS labels, properties(n) AS props",
                )
            ]
            edges = [
                GraphEdge(r["source"], r["target"], r["type"], r["status"])
                for r in self._run(
                    session,
                    f"MATCH (a)-[r]->(b) WHERE {spec.source} AND {spec.target} "
                    f"AND {self._scope.predicate('a')} AND {self._scope.predicate('b')} "
                    "RETURN elementId(a) AS source, elementId(b) AS target, "
                    "type(r) AS type, r.status AS status",
                )
            ]
        return GraphFragment.of(nodes, edges)

    def distinct_values(self, label: str, prop: str) -> tuple[str, ...]:
        # label/prop are catalog-controlled identifiers, never user input
        query = _DISTINCT.format(
            label=_identifier(label), prop=_identifier(prop),
            scope=self._scope.predicate("n"),
        )
        with self._db.session() as session:
            return tuple(r["value"] for r in self._run(session, query))

    def session_overview(self, node_id: NodeId) -> SessionOverview | None:
        scope_m = self._scope.predicate("m")
        scope_s = self._scope.predicate("s")
        quality = self._quality.predicate("m")

        with self._db.session() as session:
            head = self._run(
                session,
                _SESSION.format(scope=scope_s, scope_p=self._scope.predicate("p")),
                id=node_id,
            ).single()
            if head is None:
                return None

            counts = self._run(
                session, _SESSION_MESSAGES.format(scope_m=scope_m, scope_s=scope_s), id=node_id
            ).single()
            opening = self._run(
                session,
                _SESSION_OPENING.format(scope_m=scope_m, scope_s=scope_s, quality=quality),
                id=node_id,
            ).single()
            tools = [
                (r["tool"], r["uses"])
                for r in self._run(
                    session, _SESSION_TOOLS.format(scope_m=scope_m, scope_s=scope_s), id=node_id
                )
            ]
            files = [
                (r["name"], r["touches"])
                for r in self._run(
                    session,
                    _SESSION_FILES.format(
                        scope_m=scope_m, scope_s=scope_s, scope_f=self._scope.predicate("f")
                    ),
                    id=node_id,
                )
            ]
            knowledge = [
                (next((l for l in r["labels"] if l != "Knowledge"), "Knowledge"), r["id"])
                for r in self._run(
                    session,
                    _SESSION_KNOWLEDGE.format(
                        scope_k=self._scope.predicate("k"), scope_s=scope_s
                    ),
                    id=node_id,
                )
            ]

        cwd = head["cwd"]
        return SessionOverview(
            id=node_id,
            name=head["displayTitle"] or head["title"] or head["id"] or "session",
            opening_ask=(opening["text"] if opening else None),
            started_at=head["started"],
            ended_at=head["ended"],
            duration_minutes=head["minutes"],
            messages=counts["total"],
            user_messages=counts["user"],
            assistant_messages=counts["assistant"],
            # The folder name is the fallback for a session with no project edge.
            project=head["project"] or (project_name(cwd) if cwd else None),
            agent=head["agent"] or "claude-code",
            tools=tuple(tools),
            files=tuple(files),
            knowledge=tuple(knowledge),
        )

    def customizations(self) -> Mapping[str, int]:
        """Edits a human made by hand. A wipe-and-rebuild reverts every one of
        them, so the reset flow counts them first and says so out loud."""
        with self._db.session() as session:
            # Which types carry a hand-set name comes from the catalog, so a
            # newly renamable type is counted here without this query changing.
            renamed = self._run(
                session,
                f"MATCH (n) WHERE {self._renamed_predicate} "
                f"AND {self._scope.predicate('n')} RETURN count(n) AS c",
            ).single()["c"]
            recategorized = self._run(
                session,
                "MATCH (k) WHERE k.recategorized IS NOT NULL "
                f"AND {self._scope.predicate('k')} RETURN count(k) AS c",
            ).single()["c"]
        return {"renamedNodes": renamed, "recategorizedItems": recategorized}

    # --------------------------------------------------------------- writes
    def apply(self, node_id: NodeId, change: CategoryChange) -> GraphNode:
        scope = self._scope.predicate("n")
        if isinstance(change, Relabel):
            query, params = _RELABEL.format(scope=scope), {
                "id": node_id, "old": change.old_label,
                "new": change.new_label, "props": dict(change.props),
            }
        elif isinstance(change, SetProperty):
            query, params = _SET_PROPS.format(scope=scope), {
                "id": node_id, "props": {change.prop: change.value},
            }
        else:  # pragma: no cover - exhaustive over CategoryChange
            raise TypeError(f"unsupported change: {change!r}")

        with self._db.session() as session:
            record = self._run(session, query, **params).single()
        if record is None:
            # Either it doesn't exist, or it belongs to another organization —
            # both are "not found" from inside this scope, deliberately.
            raise NotFoundError("node not found", detail={"id": node_id})
        return _node(record["id"], record["labels"], record["props"])

    def wipe(self) -> None:
        """Clears the active organization only — never the whole database."""
        with self._db.session() as session:
            self._run(session, _WIPE.format(scope=self._scope.predicate("n")))

    def counts(self) -> tuple[int, int]:
        with self._db.session() as session:
            return (
                self._run(
                    session, _COUNT_NODES.format(scope=self._scope.predicate("n"))
                ).single()["c"],
                self._run(session, _COUNT_RELS.format(
                    scope_a=self._scope.predicate("a"), scope_b=self._scope.predicate("b")
                )).single()["c"],
            )

    # --------------------------------------------------------------- cypher
    def run_read(self, query: str) -> GraphFragment:
        """Render whatever the query returns as a fragment plus scalar rows.

        Tenancy is enforced twice, because neither way is sufficient alone.

        *On the way out*, node results belonging to another organization are
        dropped, along with the edges that touched them. That cannot be defeated
        by the query text, but it is applied after `LIMIT`, so an unscoped query
        spends its limit on rows it will then discard.

        *On the way in*, the active organization is bound to `$org`. That closes
        the gap the outbound filter cannot: a table of scalars (`RETURN count(*)`)
        has no node to attribute to a tenant, so it was never filtered at all.
        With `$org` available, `WHERE m.orgId = $org` is scoped correctly — and
        nothing has to splice a tenant id into the query text to get there.
        """
        params = dict(self._scope.params)
        return self._db.read(lambda tx: self._collect(tx, query, params))

    def _in_scope(self, node: Node) -> bool:
        return node.get(ORG_PROP) == self._scope.org_id

    def _collect(self, tx, query: str, params: dict[str, Any] | None = None) -> GraphFragment:
        nodes: dict[str, GraphNode] = {}
        edges: list[GraphEdge] = []
        rows: list[dict[str, Any]] = []

        def walk(value: Any) -> None:
            if len(nodes) > self._node_limit:
                return
            if isinstance(value, Node):
                if not self._in_scope(value):
                    return  # another organization's data never reaches the client
                nodes.setdefault(value.element_id,
                                 _node(value.element_id, list(value.labels), dict(value)))
            elif isinstance(value, Relationship):
                if not (self._in_scope(value.start_node) and self._in_scope(value.end_node)):
                    return
                walk(value.start_node)
                walk(value.end_node)
                edges.append(GraphEdge(
                    value.start_node.element_id, value.end_node.element_id,
                    value.type, value.get("status"),
                ))
            elif isinstance(value, Path):
                for item in (*value.nodes, *value.relationships):
                    walk(item)
            elif isinstance(value, (list, tuple)):
                for item in value:
                    walk(item)

        for record in tx.run(query, **(params or {})):
            scalars = {}
            for key, value in record.items():
                if isinstance(value, (Node, Relationship, Path, list, tuple)):
                    walk(value)
                else:
                    scalars[key] = value
            if scalars:
                rows.append(scalars)
            if len(rows) > self._row_limit or len(nodes) > self._node_limit:
                break

        # Connect the dots: show edges among returned nodes even when the query
        # only RETURNed the nodes themselves.
        if nodes:
            for record in tx.run(
                "MATCH (a)-[rel]->(b) WHERE elementId(a) IN $ids AND elementId(b) IN $ids "
                "RETURN elementId(a) AS s, elementId(b) AS t, type(rel) AS ty, "
                "rel.status AS st",
                ids=list(nodes),
            ):
                edges.append(GraphEdge(record["s"], record["t"], record["ty"], record["st"]))

        return GraphFragment.of(nodes.values(), edges, rows)


def _identifier(value: str) -> str:
    if not value.isidentifier():
        raise ValueError(f"unsafe identifier: {value!r}")
    return value


# Each aggregate is its own query on purpose: combining them would need either
# a cartesian product (which multiplies the counts) or collect/unwind gymnastics
# that read worse than four honest statements.
# The project comes from the node rather than from `cwd`: a project may span
# several directories, and a renamed one must not go on showing a folder name.
_SESSION = """
MATCH (s:Session) WHERE elementId(s) = $id AND {scope}
OPTIONAL MATCH (s)-[:IN_PROJECT]->(p:Project) WHERE {scope_p}
RETURN s.id AS id, s.title AS title, s.displayTitle AS displayTitle,
       s.cwd AS cwd, s.agent AS agent,
       coalesce(p.displayName, p.name) AS project,
       toString(s.startedAt) AS started, toString(s.endedAt) AS ended,
       duration.between(s.startedAt, s.endedAt).minutes AS minutes
"""

_SESSION_MESSAGES = """
MATCH (m:Message)-[:IN_SESSION]->(s:Session)
WHERE elementId(s) = $id AND {scope_m} AND {scope_s}
RETURN count(m) AS total,
       count(CASE WHEN m.role = 'user' THEN 1 END) AS user,
       count(CASE WHEN m.role = 'assistant' THEN 1 END) AS assistant
"""

# The first user message with enough substance to say what the session is for —
# the stored title is a 70-character prefix of it, which is rarely the point.
_SESSION_OPENING = """
MATCH (m:Message)-[:IN_SESSION]->(s:Session)
WHERE elementId(s) = $id AND {scope_m} AND {scope_s}
  AND m.role = 'user' AND {quality}
RETURN m.text AS text ORDER BY m.ts LIMIT 1
"""

_SESSION_TOOLS = """
MATCH (m:Message)-[:IN_SESSION]->(s:Session)
WHERE elementId(s) = $id AND {scope_m} AND {scope_s} AND m.tools IS NOT NULL
UNWIND m.tools AS tool
RETURN tool, count(*) AS uses ORDER BY uses DESC, tool LIMIT 8
"""

_SESSION_FILES = """
MATCH (m:Message)-[:IN_SESSION]->(s:Session)
WHERE elementId(s) = $id AND {scope_m} AND {scope_s}
MATCH (m)-[:TOUCHED]->(f:Entity)
WHERE f.kind = 'file' AND {scope_f}
RETURN f.name AS name, count(DISTINCT m) AS touches
ORDER BY touches DESC, name LIMIT 8
"""

_SESSION_KNOWLEDGE = """
MATCH (k:Knowledge)-[:FROM_SESSION]->(s:Session)
WHERE elementId(s) = $id AND {scope_k} AND {scope_s}
RETURN labels(k) AS labels, k.id AS id LIMIT 20
"""
