"""Reading and changing an item's category."""
from __future__ import annotations

from dataclasses import dataclass

from ..domain.categories import CategoryContext, CategoryResolver, CategoryState
from ..domain.errors import NotFoundError, ValidationError
from ..domain.graph import GraphNode, NodeId
from ..domain.ports import GraphReadPort, GraphWritePort
from ..domain.presentation import NodePresenter


@dataclass(frozen=True, slots=True)
class CategoryChanged:
    node: GraphNode
    previous: str | None
    current: str | None
    unchanged: bool = False


class CategoryService:
    """Orchestrates: load the node, let a policy plan the change, apply it.

    The service holds no knowledge of labels, kinds or slots — that is the
    resolver's job. It only enforces the use-case invariants (the node exists,
    a no-op is reported as such).
    """

    def __init__(
        self,
        reader: GraphReadPort,
        writer: GraphWritePort,
        resolver: CategoryResolver,
        presenter: NodePresenter,
    ):
        self._reader = reader
        self._writer = writer
        self._resolver = resolver
        self._presenter = presenter

    def _context(self) -> CategoryContext:
        return CategoryContext(entity_kinds=self._reader.distinct_values("Entity", "kind"))

    def _load(self, node_id: NodeId) -> GraphNode:
        node = self._reader.fetch(node_id)
        if node is None:
            raise NotFoundError("node not found", detail={"id": node_id})
        return node

    def describe(self, node_id: NodeId) -> CategoryState:
        return self._resolver.describe(self._load(node_id), self._context())

    def vocabulary(self) -> CategoryContext:
        return self._context()

    def change(self, node_id: NodeId, target: str) -> CategoryChanged:
        target = (target or "").strip()
        if not target:
            raise ValidationError("category is required")

        node = self._load(node_id)
        state = self._resolver.describe(node, self._context())
        if not state.editable:
            raise ValidationError(state.reason or "this item has no editable category")
        if state.current == target:
            return CategoryChanged(
                node=self._presenter.node(node),
                previous=state.current,
                current=state.current,
                unchanged=True,
            )

        change = self._resolver.plan(node, target)
        updated = self._writer.apply(node_id, change)
        return CategoryChanged(
            node=self._presenter.node(updated),
            previous=state.current,
            current=self._resolver.describe(updated, self._context()).current,
        )
