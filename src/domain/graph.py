"""Graph value objects.

These are the only shapes that cross a port boundary. Repositories return them;
services compose them; the HTTP layer maps them to response schemas. They are
frozen so a fragment can be cached, shared, or merged without aliasing bugs.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any, Iterable, Mapping

NodeId = str


@dataclass(frozen=True, slots=True)
class GraphNode:
    """A node as the application talks about it — never a driver object."""

    id: NodeId
    labels: tuple[str, ...]
    props: Mapping[str, Any] = field(default_factory=dict)
    # Derived, presentation-facing fields. Filled in by the presenter so every
    # delivery mechanism shows the same title for the same node.
    type: str = ""
    #: Shortened for labelling — this is what a canvas node or a card shows.
    name: str = ""
    #: The same name at full length, for headings, tooltips and the rename box.
    #: Never `None` once presented; equal to `name` when nothing was cut.
    full_name: str = ""
    # Search-only annotations; None outside a search result.
    score: float | None = None
    direct: bool | None = None
    degree: int | None = None

    def with_presentation(
        self, *, type: str, name: str, full_name: str | None = None
    ) -> "GraphNode":
        return replace(self, type=type, name=name, full_name=full_name or name)


@dataclass(frozen=True, slots=True)
class GraphEdge:
    source: NodeId
    target: NodeId
    type: str
    status: str | None = None

    @property
    def key(self) -> tuple[str, str, str]:
        return (self.source, self.type, self.target)


@dataclass(frozen=True, slots=True)
class GraphFragment:
    """A piece of graph: nodes plus the edges among them.

    Every read use case returns one of these, so the client renders search,
    expansion, the knowledge subgraph and Cypher results through one code path.
    `rows` carries scalar (tabular) results, which only Cypher produces.
    """

    nodes: tuple[GraphNode, ...] = ()
    edges: tuple[GraphEdge, ...] = ()
    rows: tuple[Mapping[str, Any], ...] = ()

    @staticmethod
    def of(
        nodes: Iterable[GraphNode] = (),
        edges: Iterable[GraphEdge] = (),
        rows: Iterable[Mapping[str, Any]] = (),
    ) -> "GraphFragment":
        """Build a fragment, de-duplicating nodes by id and edges by key."""
        seen_nodes: dict[NodeId, GraphNode] = {}
        for n in nodes:
            seen_nodes.setdefault(n.id, n)
        seen_edges: dict[tuple[str, str, str], GraphEdge] = {}
        for e in edges:
            seen_edges.setdefault(e.key, e)
        return GraphFragment(
            nodes=tuple(seen_nodes.values()),
            edges=tuple(seen_edges.values()),
            rows=tuple(rows),
        )

    def merge(self, other: "GraphFragment") -> "GraphFragment":
        return GraphFragment.of(
            self.nodes + other.nodes, self.edges + other.edges, self.rows + other.rows
        )

    @property
    def is_empty(self) -> bool:
        return not self.nodes and not self.rows


@dataclass(frozen=True, slots=True)
class SubgraphSpec:
    """Cypher predicates that select a subgraph, one per variable name.

    Passing all three (rather than one string the adapter string-replaces) keeps
    the *rule* in the domain and leaves the adapter with nothing to interpret.
    """

    node: str
    source: str
    target: str


@dataclass(frozen=True, slots=True)
class SessionOverview:
    """What a session was actually about, derived from the graph.

    A session's stored title is the first 70 characters of whatever was typed
    first, which for a three-hour debugging run says almost nothing. These are
    the facts that do: what was asked, how long it ran, what it worked on, and
    what was learned.
    """

    id: NodeId
    name: str
    opening_ask: str | None = None
    started_at: str | None = None
    ended_at: str | None = None
    duration_minutes: int | None = None
    messages: int = 0
    user_messages: int = 0
    assistant_messages: int = 0
    project: str | None = None
    agent: str = "claude-code"
    #: (tool, times used), most used first.
    tools: tuple[tuple[str, int], ...] = ()
    #: (file name, times touched), most touched first.
    files: tuple[tuple[str, int], ...] = ()
    #: Distilled knowledge captured from this session.
    knowledge: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True, slots=True)
class SearchHit:
    """One vector-search result, before it is turned into a fragment."""

    id: NodeId
    text: str
    role: str
    score: float
    session_id: str | None = None
    session_node_id: NodeId | None = None
    session_title: str | None = None
    #: Empty for a message hit, which is always rendered as a Message. A
    #: knowledge hit carries its real labels and properties so a Fix comes back
    #: looking like a Fix rather than like a message that happens to say one.
    labels: tuple[str, ...] = ()
    props: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class LoadStats:
    """Counts returned by a knowledge-document load, keyed by kind."""

    counts: Mapping[str, int] = field(default_factory=dict)

    def merge(self, other: "LoadStats") -> "LoadStats":
        keys = set(self.counts) | set(other.counts)
        return LoadStats({k: self.counts.get(k, 0) + other.counts.get(k, 0) for k in keys})

    @property
    def total(self) -> int:
        return sum(self.counts.values())
