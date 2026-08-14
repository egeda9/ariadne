"""In-memory adapters.

These exist to prove the point of the ports: every one is a plain class with no
base class and no framework, and the services above cannot tell them apart from
the Neo4j and Ollama adapters. The whole test suite runs with no Docker, no
database and no network.
"""
from __future__ import annotations

from dataclasses import replace
from typing import Any, Iterable, Mapping, Sequence

from src.domain.catalog import CATALOG
from src.domain.categories import CategoryChange, Relabel, SetProperty
from src.domain.errors import ConflictError, NotFoundError
from src.domain.organizations import Organization
from src.domain.graph import (
    GraphEdge,
    GraphFragment,
    GraphNode,
    LoadStats,
    NodeId,
    SearchHit,
    SessionOverview,
    SubgraphSpec,
)


class InMemoryGraph:
    """Satisfies GraphReadPort, GraphWritePort and CypherPort.

    `subgraph` honours only the labels in the spec, not the full Cypher — enough
    to exercise the services, and a reminder that the predicate is the domain's
    to build and the adapter's to interpret.
    """

    def __init__(self, nodes: Iterable[GraphNode] = (), edges: Iterable[GraphEdge] = ()):
        self.nodes: dict[NodeId, GraphNode] = {n.id: n for n in nodes}
        self.edges: list[GraphEdge] = list(edges)
        self.wiped = False

    # ---- reads
    def seed(self) -> GraphFragment:
        return GraphFragment.of(
            [n for n in self.nodes.values() if "Project" in n.labels]
        )

    def neighbours(self, node_id: NodeId, limit: int) -> GraphFragment:
        touching = [e for e in self.edges if node_id in (e.source, e.target)][:limit]
        ids = {e.source for e in touching} | {e.target for e in touching}
        return GraphFragment.of(
            [self.nodes[i] for i in ids if i in self.nodes and i != node_id], touching
        )

    def fetch(self, node_id: NodeId) -> GraphNode | None:
        node = self.nodes.get(node_id)
        if node is None:
            return None
        degree = sum(1 for e in self.edges if node_id in (e.source, e.target))
        return GraphNode(
            id=node.id, labels=node.labels, props=node.props, degree=degree
        )

    def subgraph(self, spec: SubgraphSpec) -> GraphFragment:
        wanted = {label for label in _labels_in(spec.node)}
        selected = [
            n
            for n in self.nodes.values()
            if wanted & set(n.labels) and not (n.props.get("kind") == "file")
        ]
        ids = {n.id for n in selected}
        return GraphFragment.of(
            selected, [e for e in self.edges if e.source in ids and e.target in ids]
        )

    def distinct_values(self, label: str, prop: str) -> tuple[str, ...]:
        return tuple(
            sorted(
                {
                    str(n.props[prop])
                    for n in self.nodes.values()
                    if label in n.labels and n.props.get(prop)
                }
            )
        )

    def session_overview(self, node_id: NodeId):
        node = self.nodes.get(node_id)
        if node is None or "Session" not in node.labels:
            return None
        return SessionOverview(
            id=node_id,
            name=str(node.props.get("displayTitle") or node.props.get("title") or node_id),
            opening_ask="Please debug the failing import job end to end.",
            messages=3, user_messages=1, assistant_messages=2,
            duration_minutes=95, project="repo",
            tools=(("Bash", 12), ("Read", 4)),
            files=(("loader.py", 3),),
            knowledge=(("Fix", "fix-1"),),
        )

    def customizations(self) -> Mapping[str, int]:
        overrides = {t.rename_prop for t in CATALOG.renamable_types}
        return {
            "renamedNodes": sum(
                1 for n in self.nodes.values()
                if any(n.props.get(prop) for prop in overrides)
            ),
            "recategorizedItems": sum(
                1 for n in self.nodes.values() if n.props.get("recategorized")
            ),
        }

    # ---- writes
    def apply(self, node_id: NodeId, change: CategoryChange) -> GraphNode:
        node = self.nodes[node_id]
        props = dict(node.props)
        labels = list(node.labels)

        if isinstance(change, Relabel):
            labels = [l for l in labels if l != change.old_label] + [change.new_label]
            for key, value in change.props.items():
                if value is None:
                    props.pop(key, None)
                else:
                    props[key] = value
        elif isinstance(change, SetProperty):
            # `SET n += {p: null}` removes the property in Neo4j; match that,
            # otherwise a cleared rename would linger here but not in production.
            if change.value is None:
                props.pop(change.prop, None)
            else:
                props[change.prop] = change.value

        updated = GraphNode(id=node_id, labels=tuple(labels), props=props)
        self.nodes[node_id] = updated
        return updated

    def wipe(self) -> None:
        self.nodes.clear()
        self.edges.clear()
        self.wiped = True

    def counts(self) -> tuple[int, int]:
        return len(self.nodes), len(self.edges)

    # ---- cypher
    def run_read(self, query: str) -> GraphFragment:
        return GraphFragment.of(self.nodes.values(), self.edges, [{"query": query}])


def _labels_in(predicate: str) -> list[str]:
    """Pull `n:Label` occurrences out of the generated predicate."""
    return [
        chunk.split(":", 1)[1].split(" ", 1)[0].strip("()")
        for chunk in predicate.replace("(", " ").replace(")", " ").split()
        if chunk.startswith("n:")
    ]


class FakeEmbedder:
    model = "fake-embed"

    def __init__(self, dimensions: int = 4):
        self.dimensions = dimensions
        self.calls: list[str] = []

    def embed(self, text: str) -> Sequence[float]:
        self.calls.append(text)
        return [float(len(text) % 7)] * self.dimensions


class FakeVectorIndex:
    def __init__(self, hits: Sequence[SearchHit] = (), embedded: int | None = None):
        self._hits = list(hits)
        self._pending: list[tuple[str, str]] = []
        self.stored: list[Mapping[str, Any]] = []
        self.failed: list[str] = []
        self.dimensions: int | None = None
        # None = "derive it from what was stored"; set it to model an org that
        # was embedded in an earlier run.
        self.embedded = embedded
        self.session_bounds: list[int | None] = []  # what `sessions` each call asked for

    def search(self, vector: Sequence[float], k: int) -> Sequence[SearchHit]:
        return self._hits[:k]

    def ensure_index(self, dimensions: int) -> None:
        self.dimensions = dimensions

    def queue(self, rows: Sequence[tuple[str, str]]) -> None:
        self._pending = list(rows)

    def pending(self, limit: int, sessions: int | None = None) -> Sequence[tuple[str, str]]:
        self.session_bounds.append(sessions)
        return self._pending[:limit]

    def count_pending(self, sessions: int | None = None) -> int:
        return len(self._pending)

    def count_embedded(self) -> int:
        return self.embedded if self.embedded is not None else len(self.stored)

    def store(self, rows: Sequence[Mapping[str, Any]]) -> None:
        self.stored.extend(rows)
        done = {row["id"] for row in rows}
        self._pending = [row for row in self._pending if row[0] not in done]

    def mark_failed(self, node_id: NodeId) -> None:
        self.failed.append(node_id)
        self._pending = [row for row in self._pending if row[0] != node_id]


class FakeKnowledgeRepository:
    def __init__(self) -> None:
        self.documents: list[Mapping[str, Any]] = []

    def load(self, document: Mapping[str, Any]) -> LoadStats:
        self.documents.append(document)
        return LoadStats({kind: len(document.get(kind, []) or []) for kind in
                          ("entities", "facts", "queries", "findings",
                           "fixes", "decisions", "procedures", "notes")})


class FakeDocumentSource:
    location = "examples/<fake>"

    def __init__(self, documents: Sequence[tuple[str, Mapping[str, Any]]] = ()):
        self._documents = list(documents)

    def documents(self) -> Iterable[tuple[str, Mapping[str, Any]]]:
        return list(self._documents)


class FakeTranscriptSource:
    def __init__(self, sessions: Mapping[str, Any] | None = None, messages: Sequence[Any] = ()):
        self._sessions = sessions or {}
        self._messages = list(messages)

    def describe(self) -> str:
        return "fixtures"

    def read(self) -> tuple[Mapping[str, Any], Sequence[Any]]:
        return self._sessions, self._messages


class FakeProvenanceRepository:
    def __init__(self) -> None:
        self.setup_called = False
        self.loaded = False

    def setup(self) -> None:
        self.setup_called = True

    def load(self, sessions: Mapping[str, Any], messages: Sequence[Any]) -> Mapping[str, int]:
        self.loaded = True
        return {"sessions": len(sessions), "messages": len(messages)}


class FakeProjectGrouping:
    """Satisfies ProjectGroupingPort against an `InMemoryGraph`.

    It performs the plan the domain handed it — it does not re-decide anything,
    which is the point: if this fake had to think, the policy would be in the
    wrong place.
    """

    def __init__(self, graph: "InMemoryGraph"):
        self._graph = graph

    def merge(self, plan) -> int:
        target = self._graph.nodes[plan.target]
        self._graph.nodes[plan.target] = replace(
            target,
            props={**target.props, "paths": list(plan.paths), "pinned": list(plan.pinned)},
        )
        moved = 0
        for i, edge in enumerate(self._graph.edges):
            if edge.type == "IN_PROJECT" and edge.target == plan.source:
                self._graph.edges[i] = GraphEdge(edge.source, plan.target, "IN_PROJECT")
                moved += 1
        self._graph.nodes.pop(plan.source, None)
        return moved

    def split(self, plan) -> tuple[NodeId, int]:
        source = self._graph.nodes[plan.source]
        self._graph.nodes[plan.source] = replace(
            source,
            props={
                **source.props,
                "paths": list(plan.remaining_paths),
                "pinned": list(plan.remaining_pinned),
            },
        )
        new_id = f"project-{plan.key}"
        self._graph.nodes[new_id] = GraphNode(
            id=new_id, labels=("Project",),
            props={"key": plan.key, "name": plan.name,
                   "paths": [plan.path], "pinned": [plan.path]},
        )
        moved = 0
        for i, edge in enumerate(self._graph.edges):
            if edge.type != "IN_PROJECT" or edge.target != plan.source:
                continue
            session = self._graph.nodes.get(edge.source)
            if session is not None and session.props.get("cwd") == plan.path:
                self._graph.edges[i] = GraphEdge(edge.source, new_id, "IN_PROJECT")
                moved += 1
        return new_id, moved

    def pinned_paths(self) -> Mapping[str, str]:
        return {
            path: str(n.props.get("key"))
            for n in self._graph.nodes.values()
            if "Project" in n.labels
            for path in (n.props.get("pinned") or [])
        }


class FakeResult:
    """What `session.run(...)` hands back: iterable, and answerable by `single()`."""

    def __init__(self, rows: list[dict]):
        self._rows = rows

    def __iter__(self):
        return iter(self._rows)

    def single(self):
        return self._rows[0] if self._rows else None


class FakeCypherSession:
    def __init__(self, recorder: list, rows: list[dict]):
        self._recorder = recorder
        self._rows = rows

    def run(self, query: str, **params):
        self._recorder.append((query, params))
        return FakeResult(list(self._rows))

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False


class RecordingConnection:
    """A Neo4j connection that records every statement instead of running one.

    Exists so tenancy can be asserted directly: the question "did this query
    filter by org?" is answered by reading `queries`, not by trusting a comment.
    """

    def __init__(self, rows: list[dict] | None = None):
        self.queries: list[tuple[str, dict]] = []
        self._rows = rows or []

    def session(self):
        return FakeCypherSession(self.queries, self._rows)


class RecordingTaskLauncher:
    def __init__(self, running: bool = False) -> None:
        self.launched: list[tuple[str, str | None, tuple[str, ...]]] = []
        self.is_running = running

    def launch(self, name: str, org_id: str | None = None,
               args: Sequence[str] = ()) -> str:
        if self.is_running:
            return "already running"
        self.launched.append((name, org_id, tuple(args)))
        return "launched (fake)"

    def running(self, name: str, org_id: str | None = None) -> bool:
        return self.is_running


class FakeOrganizations:
    """In-memory tenancy. Mirrors the real repository's contract, including the
    conflict on a duplicate id and 'not found' returning None."""

    def __init__(self, orgs: Iterable[Organization] = ()):
        self.orgs: dict[str, Organization] = {o.id: o for o in orgs}
        self.deleted: list[str] = []

    def list(self):
        return sorted(self.orgs.values(), key=lambda o: o.name.lower())

    def get(self, org_id: str):
        return self.orgs.get(org_id)

    def create(self, org_id: str, name: str) -> Organization:
        if org_id in self.orgs:
            raise ConflictError(f"an organization with the id '{org_id}' already exists")
        org = Organization(id=org_id, name=name, created_at="2026-01-01T00:00:00Z")
        self.orgs[org_id] = org
        return org

    def rename(self, org_id: str, name: str) -> Organization:
        if org_id not in self.orgs:
            raise NotFoundError("organization not found")
        current = self.orgs[org_id]
        self.orgs[org_id] = Organization(
            id=current.id, name=name, created_at=current.created_at,
            sessions=current.sessions, messages=current.messages,
            knowledge=current.knowledge,
        )
        return self.orgs[org_id]

    def delete(self, org_id: str) -> int:
        self.orgs.pop(org_id, None)
        self.deleted.append(org_id)
        return 0
