"""Grouping projects by hand — the override on the automatic name rule."""
from __future__ import annotations

from dataclasses import dataclass

from ..domain.errors import NotFoundError
from ..domain.graph import GraphNode, NodeId
from ..domain.ports import GraphReadPort, ProjectGroupingPort
from ..domain.presentation import NodePresenter
from ..domain.projects import KEY_PROP, GroupingPolicy


@dataclass(frozen=True, slots=True)
class Grouped:
    """The outcome of a merge: what is left, and what it cost."""

    project: GraphNode
    absorbed: str
    paths_moved: int
    sessions_moved: int


@dataclass(frozen=True, slots=True)
class Ungrouped:
    """The outcome of a split: the directory's new home and its old one."""

    project: GraphNode
    remaining: GraphNode
    path: str
    sessions_moved: int


class ProjectService:
    def __init__(
        self,
        reader: GraphReadPort,
        grouping: ProjectGroupingPort,
        policy: GroupingPolicy,
        presenter: NodePresenter,
    ):
        self._reader = reader
        self._grouping = grouping
        self._policy = policy
        self._presenter = presenter

    def _project(self, node_id: NodeId) -> GraphNode:
        node = self._reader.fetch(node_id)
        if node is None:
            raise NotFoundError("project not found", detail={"id": node_id})
        # Presented on the way in, not only on the way out: the plan quotes the
        # project by name in what the user is told, and a raw node has none.
        return self._presenter.node(node)

    def group(self, source_id: NodeId, target_id: NodeId) -> Grouped:
        """Fold one project into another — "these two are the same project".

        Every directory moves and is pinned, so the next ingest keeps them
        together instead of re-deriving the split this call just healed.
        """
        source, target = self._project(source_id), self._project(target_id)
        plan = self._policy.plan_merge(source, target)
        sessions = self._grouping.merge(plan)

        return Grouped(
            project=self._presenter.node(self._project(target_id)),
            absorbed=plan.source_name,
            paths_moved=len(self._policy.paths_of(source)),
            sessions_moved=sessions,
        )

    def ungroup(self, project_id: NodeId, path: str) -> Ungrouped:
        """Lift one directory out into a project of its own.

        The new project's key is chosen from the keys already in use, so it
        cannot collide with the project the path is leaving — which is the whole
        difficulty, since they collided by name in the first place.
        """
        source = self._project(project_id)
        taken = self._reader.distinct_values("Project", KEY_PROP)
        plan = self._policy.plan_split(source, path, taken)
        new_id, sessions = self._grouping.split(plan)

        return Ungrouped(
            project=self._presenter.node(self._project(new_id)),
            remaining=self._presenter.node(self._project(project_id)),
            path=path,
            sessions_moved=sessions,
        )
