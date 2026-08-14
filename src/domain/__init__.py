"""Domain layer — the pure core.

Nothing in here imports FastAPI, neo4j, requests, or touches the filesystem.
It holds the vocabulary of the application (graph fragments, node types,
categories), the rules that operate on that vocabulary, and the *ports* the
outside world must implement. Everything else in `src/` depends inward on this
package; this package depends on nothing (Dependency Inversion).
"""

from .errors import (
    ConflictError,
    DependencyUnavailableError,
    DomainError,
    NotFoundError,
    ValidationError,
)
from .catalog import CATALOG, NodeType, NodeTypeRegistry
from .graph import GraphEdge, GraphFragment, GraphNode, LoadStats, NodeId, SearchHit
from .organizations import ORG_PROP, Organization, OrgScope
from .presentation import NodePresenter

__all__ = [
    "CATALOG",
    "ConflictError",
    "DependencyUnavailableError",
    "DomainError",
    "GraphEdge",
    "GraphFragment",
    "GraphNode",
    "LoadStats",
    "NodeId",
    "NodePresenter",
    "NodeType",
    "NodeTypeRegistry",
    "ORG_PROP",
    "NotFoundError",
    "OrgScope",
    "Organization",
    "SearchHit",
    "ValidationError",
]
