"""Turning stored nodes into presentable ones.

Naming a node used to be an if-chain over labels that every delivery mechanism
had to agree with. Here it is one collaborator driven by the catalog, applied
centrally in the application layer — so the graph canvas, the result cards, the
detail panel and any future CLI all title a node identically.
"""
from __future__ import annotations

from typing import Any, Iterable, Mapping

from .catalog import NodeTypeRegistry
from .graph import GraphFragment, GraphNode

# Properties that are storage detail, never presentation. `embedding` in
# particular is thousands of floats and must never reach a client.
_STRIPPED = ("embedding",)

# Long text is truncated at the edge so one giant node can't dominate a payload.
_TRUNCATE = {"text": 400, "sql": 2000, "content": 4000}


class NodePresenter:
    """Decorates raw nodes with their type and display name."""

    def __init__(self, registry: NodeTypeRegistry):
        self._registry = registry

    def props(self, props: Mapping[str, Any]) -> dict[str, Any]:
        clean: dict[str, Any] = {}
        for key, value in props.items():
            if key in _STRIPPED:
                continue
            if isinstance(value, str) and key in _TRUNCATE and len(value) > _TRUNCATE[key]:
                value = value[: _TRUNCATE[key]] + "…"
            clean[key] = _serialisable(value)
        return clean

    def node(self, node: GraphNode) -> GraphNode:
        node_type = self._registry.resolve(node.labels)
        props = self.props(node.props)
        return GraphNode(
            id=node.id,
            labels=node.labels,
            props=props,
            type=node_type.label,
            name=node_type.title(props),
            full_name=node_type.title(props, truncate=False),
            score=node.score,
            direct=node.direct,
            degree=node.degree,
        )

    def nodes(self, nodes: Iterable[GraphNode]) -> tuple[GraphNode, ...]:
        return tuple(self.node(n) for n in nodes)

    def fragment(self, fragment: GraphFragment) -> GraphFragment:
        return GraphFragment(
            nodes=self.nodes(fragment.nodes),
            edges=fragment.edges,
            rows=tuple({k: _serialisable(v) for k, v in row.items()} for row in fragment.rows),
        )


def _serialisable(value: Any) -> Any:
    """Neo4j temporal types render as opaque objects — make them ISO strings."""
    iso = getattr(value, "iso_format", None)
    if callable(iso):
        try:
            return iso()
        except Exception:  # pragma: no cover - defensive
            return str(value)
    return value
