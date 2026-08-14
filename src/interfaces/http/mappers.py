"""Domain -> wire. One direction, one place."""
from __future__ import annotations

from ...application.categorization import CategoryChanged
from ...application.renaming import Renamed
from ...domain.categories import CategoryResolver, CategoryState
from ...domain.catalog import STRUCTURAL_EDGES, NodeTypeRegistry
from ...domain.graph import GraphFragment, GraphNode, LoadStats
from .schemas import (
    CategoryChangeResponse,
    CategoryOptionSchema,
    CategoryStateSchema,
    EdgeSchema,
    FragmentSchema,
    LoadStatsSchema,
    MetaSchema,
    NodeSchema,
    NodeTypeSchema,
    RenameResponse,
)


def node_to_schema(node: GraphNode) -> NodeSchema:
    return NodeSchema(
        id=node.id,
        type=node.type or (node.labels[0] if node.labels else "Node"),
        labels=list(node.labels),
        name=node.name,
        fullName=node.full_name or node.name,
        props=dict(node.props),
        score=node.score,
        direct=node.direct,
        degree=node.degree,
    )


def fragment_to_schema(fragment: GraphFragment) -> FragmentSchema:
    return FragmentSchema(
        nodes=[node_to_schema(n) for n in fragment.nodes],
        edges=[
            EdgeSchema(source=e.source, target=e.target, type=e.type, status=e.status)
            for e in fragment.edges
        ],
        rows=[dict(r) for r in fragment.rows],
    )


def stats_to_schema(stats: LoadStats) -> LoadStatsSchema:
    return LoadStatsSchema(counts=dict(stats.counts), total=stats.total)


def category_state_to_schema(state: CategoryState) -> CategoryStateSchema:
    return CategoryStateSchema(
        editable=state.editable,
        dimension=state.dimension,  # type: ignore[arg-type]
        current=state.current,
        options=[
            CategoryOptionSchema(value=o.value, display=o.display, color=o.color)
            for o in state.options
        ],
        allowsNew=state.allows_new,
        reason=state.reason,
    )


def category_change_to_schema(result: CategoryChanged) -> CategoryChangeResponse:
    return CategoryChangeResponse(
        node=node_to_schema(result.node),
        previous=result.previous,
        current=result.current,
        unchanged=result.unchanged,
    )


def rename_to_schema(result: "Renamed") -> RenameResponse:
    return RenameResponse(
        node=node_to_schema(result.node),
        previous=result.previous,
        current=result.current,
        cleared=result.cleared,
    )


def registry_to_schema(registry: NodeTypeRegistry, resolver: CategoryResolver) -> MetaSchema:
    """The catalog, shipped to the client so both ends render the same way.

    `editableCategory` is answered by asking the real resolver, not by
    re-stating its rules here — so the client can hide the control (and skip the
    request) for types like Message without duplicating the policy.
    """

    def editable(label: str) -> bool:
        probe = GraphNode(id="", labels=(label,), props={})
        return resolver.policy_for(probe) is not None

    return MetaSchema(
        nodeTypes=[
            NodeTypeSchema(
                label=t.label, display=t.display, color=t.color, shape=t.shape,
                size=t.size, rank=t.rank, isKnowledge=t.is_knowledge,
                recategorizable=t.recategorizable, editableCategory=editable(t.label),
                renamable=t.renamable, renameProp=t.rename_prop,
                bodyProps=list(t.body_props),
            )
            for t in registry.all
        ],
        structuralEdges=list(STRUCTURAL_EDGES),
        categories=list(registry.categories),
    )
