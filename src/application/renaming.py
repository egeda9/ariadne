"""Renaming a node — today, sessions."""
from __future__ import annotations

from dataclasses import dataclass

from ..domain.errors import NotFoundError
from ..domain.graph import GraphNode, NodeId
from ..domain.ports import GraphReadPort, GraphWritePort
from ..domain.presentation import NodePresenter
from ..domain.renaming import RenamePolicy


@dataclass(frozen=True, slots=True)
class Renamed:
    node: GraphNode
    previous: str | None
    current: str | None
    #: True when the override was removed and the derived title is back in use.
    cleared: bool


class RenameService:
    def __init__(
        self,
        reader: GraphReadPort,
        writer: GraphWritePort,
        policy: RenamePolicy,
        presenter: NodePresenter,
    ):
        self._reader = reader
        self._writer = writer
        self._policy = policy
        self._presenter = presenter

    def rename(self, node_id: NodeId, title: str | None) -> Renamed:
        node = self._reader.fetch(node_id)
        if node is None:
            raise NotFoundError("node not found", detail={"id": node_id})

        previous = self._policy.current(node)
        change = self._policy.plan(node, title)
        updated = self._writer.apply(node_id, change)

        return Renamed(
            node=self._presenter.node(updated),
            previous=previous,
            current=self._policy.current(updated),
            cleared=change.value is None,
        )
