"""Exploring the graph: entry points, expansion, node detail, knowledge subgraph."""
from __future__ import annotations

from ..domain.catalog import NodeTypeRegistry
from ..domain.errors import NotFoundError
from ..domain.graph import GraphFragment, GraphNode, NodeId, SessionOverview
from ..domain.ports import GraphReadPort
from ..domain.presentation import NodePresenter


class ExplorationService:
    """Read-side use cases over the graph.

    Note what is *not* here: no query text. The service decides *what* to ask
    for (a subgraph matching the knowledge predicate) and the repository decides
    *how* to ask (Cypher). Swapping Neo4j for another store touches one adapter.
    """

    def __init__(
        self,
        graph: GraphReadPort,
        presenter: NodePresenter,
        registry: NodeTypeRegistry,
        *,
        expand_limit: int = 40,
    ):
        self._graph = graph
        self._presenter = presenter
        self._registry = registry
        self._expand_limit = expand_limit

    def entry_points(self) -> GraphFragment:
        """Where a new session starts: projects, busiest first."""
        return self._presenter.fragment(self._graph.seed())

    def expand(self, node_id: NodeId, limit: int | None = None) -> GraphFragment:
        """One hop out from a node."""
        return self._presenter.fragment(
            self._graph.neighbours(node_id, limit or self._expand_limit)
        )

    def detail(self, node_id: NodeId) -> GraphNode:
        node = self._graph.fetch(node_id)
        if node is None:
            raise NotFoundError("node not found", detail={"id": node_id})
        return self._presenter.node(node)

    def session_overview(self, node_id: NodeId) -> SessionOverview:
        """What a session was about, rather than the first 70 characters of it."""
        overview = self._graph.session_overview(node_id)
        if overview is None:
            raise NotFoundError("session not found", detail={"id": node_id})
        return overview

    def knowledge(self) -> GraphFragment:
        """The distilled layer: knowledge items and the typed edges among them.

        The predicate comes from the catalog, so a newly declared knowledge type
        appears here without this method changing.
        """
        return self._presenter.fragment(self._graph.subgraph(self._registry.subgraph_spec()))
