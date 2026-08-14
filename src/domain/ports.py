"""Ports — the interfaces the outside world must satisfy.

These are `Protocol`s rather than base classes: an adapter satisfies a port by
shape, so infrastructure never has to import the domain to be usable by it, and
a test can hand a service a plain object.

They are deliberately narrow (Interface Segregation). Reading the graph, writing
to it, and running ad-hoc Cypher are three ports even though one Neo4j class
implements all three — a service that only reads cannot be handed a wipe().
"""
from __future__ import annotations

from typing import Any, Iterable, Mapping, Protocol, Sequence, runtime_checkable

from .categories import CategoryChange
from .organizations import Organization
from .graph import (
    GraphEdge,
    GraphFragment,
    GraphNode,
    LoadStats,
    NodeId,
    SearchHit,
    SessionOverview,
    SubgraphSpec,
)
from .projects import MergePlan, SplitPlan


@runtime_checkable
class OrganizationPort(Protocol):
    """Tenancy CRUD.

    The only port that is not org-scoped — it is the thing that defines the
    scopes everything else runs inside.
    """

    def list(self) -> Sequence[Organization]:
        """Every organization, with counts of what each holds."""

    def get(self, org_id: str) -> Organization | None: ...

    def create(self, org_id: str, name: str) -> Organization: ...

    def rename(self, org_id: str, name: str) -> Organization: ...

    def delete(self, org_id: str) -> int:
        """Remove the org and everything inside it. Returns nodes deleted."""


@runtime_checkable
class GraphReadPort(Protocol):
    """Structural reads over the graph. Always org-scoped by construction."""

    def seed(self) -> GraphFragment:
        """Entry points into the graph (projects, busiest first)."""

    def neighbours(self, node_id: NodeId, limit: int) -> GraphFragment:
        """One hop out from a node, most interesting neighbours first."""

    def fetch(self, node_id: NodeId) -> GraphNode | None:
        """A single node with its degree, or None."""

    def subgraph(self, spec: SubgraphSpec) -> GraphFragment:
        """Every node the spec selects, plus the edges among those nodes."""

    def distinct_values(self, label: str, prop: str) -> tuple[str, ...]:
        """The vocabulary already in use for a property (e.g. Entity.kind)."""

    def session_overview(self, node_id: NodeId) -> "SessionOverview | None":
        """Everything worth knowing about one session, or None if it is not one."""

    def customizations(self) -> Mapping[str, int]:
        """Counts of hand-made edits that a rebuild would discard."""


@runtime_checkable
class GraphWritePort(Protocol):
    """Targeted writes. Anything broader belongs to a loader port."""

    def apply(self, node_id: NodeId, change: CategoryChange) -> GraphNode:
        """Execute a planned change and return the node as it now stands."""

    def wipe(self) -> None:
        """Delete every node and relationship. Destructive; guarded upstream."""

    def counts(self) -> tuple[int, int]:
        """(nodes, relationships) — for confirmation prompts."""


@runtime_checkable
class CypherPort(Protocol):
    def run_read(self, query: str) -> GraphFragment:
        """Run a read-only query, rendering nodes/relationships as a fragment.

        The active organization is supplied to the query as `$org`, so a caller
        can scope its own filtering without ever being told the id — nothing has
        to interpolate a tenant into query text.
        """


@runtime_checkable
class EmbeddingPort(Protocol):
    model: str

    def embed(self, text: str) -> Sequence[float]: ...


@runtime_checkable
class VectorIndexPort(Protocol):
    def search(self, vector: Sequence[float], k: int) -> Sequence[SearchHit]: ...

    def ensure_index(self, dimensions: int) -> None: ...

    def pending(self, limit: int, sessions: int | None = None) -> Sequence[tuple[NodeId, str]]:
        """Messages awaiting a vector, newest session first.

        `sessions` bounds the work to the N most recent sessions — a full
        history can take hours on CPU, and the newest sessions are the ones you
        are most likely to search.
        """
        ...

    def count_pending(self, sessions: int | None = None) -> int: ...

    def count_embedded(self) -> int:
        """How many messages in this org are searchable at all.

        Zero is what separates "nothing matched your query" from "this
        organization has never been embedded" — two identical-looking empty
        results with completely different fixes.
        """
        ...

    def store(self, rows: Sequence[Mapping[str, Any]]) -> None: ...

    def mark_failed(self, node_id: NodeId) -> None: ...


@runtime_checkable
class KnowledgeWritePort(Protocol):
    def load(self, document: Mapping[str, Any]) -> LoadStats:
        """Upsert one knowledge document. Idempotent by contract."""


@runtime_checkable
class DocumentSourcePort(Protocol):
    def documents(self) -> Iterable[tuple[str, Mapping[str, Any]]]:
        """(name, document) pairs — the curated knowledge base on disk."""


@runtime_checkable
class TranscriptSourcePort(Protocol):
    def read(self) -> tuple[Mapping[str, Any], Sequence[Any]]:
        """(sessions_by_id, messages) parsed from the transcript store."""

    def describe(self) -> str:
        """Human-readable account of where transcripts were read from."""


@runtime_checkable
class ProvenanceWritePort(Protocol):
    def setup(self) -> None: ...

    def load(self, sessions: Mapping[str, Any], messages: Sequence[Any]) -> Mapping[str, int]: ...


@runtime_checkable
class ProjectGroupingPort(Protocol):
    """Regrouping projects by hand. Separate from the loaders because it edits
    what an ingest produced, and separate from `GraphWritePort` because it moves
    relationships rather than setting a property."""

    def merge(self, plan: "MergePlan") -> int:
        """Fold one project into another. Returns the sessions that moved."""

    def split(self, plan: "SplitPlan") -> tuple[NodeId, int]:
        """Give one path a project of its own. Returns (new project, sessions)."""

    def pinned_paths(self) -> Mapping[str, str]:
        """path -> project key, for every hand-assigned directory."""


@runtime_checkable
class TaskLauncherPort(Protocol):
    def launch(self, name: str, org_id: str | None = None,
               args: Sequence[str] = ()) -> str:
        """Start a long job out of band; returns a status string for the caller.

        `org_id` is not optional in practice: every job these launch writes
        tenant data and cannot resolve an organization on its own.
        """

    def running(self, name: str, org_id: str | None = None) -> bool:
        """Whether that job is already in flight, so we don't start a second."""


__all__ = [
    "CypherPort",
    "OrganizationPort",
    "DocumentSourcePort",
    "EmbeddingPort",
    "GraphEdge",
    "GraphReadPort",
    "GraphWritePort",
    "KnowledgeWritePort",
    "ProjectGroupingPort",
    "ProvenanceWritePort",
    "TaskLauncherPort",
    "TranscriptSourcePort",
    "VectorIndexPort",
]
