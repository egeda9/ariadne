"""Giving a node a human-chosen name.

Only types that declare a `rename_prop` in the catalog can be renamed — today
`Session` and `Project`. The rule lives here rather than as an `if label ==
"Session"` at the edge, so the API can *report* what is renamable instead of the
client guessing, and so adding another renamable type stays a catalog edit.

The override is written to a property the ingester never touches. A session's
`title` is derived from its transcript and rewritten by every backfill; a
rename put there would survive until the next `python backfill.py` and then
silently vanish. Writing `displayTitle` instead means a rename outlives
re-ingestion, and clearing it falls back to the derived title — so "reset to the
original name" is just a rename to nothing.

A project follows the same rule for a second reason: its `name` is derived from
a directory basename *and* it is what `key` is computed from (see
`projects.py`). Renaming through `displayName` therefore relabels a project
without re-grouping it — the sessions attached to it stay attached.
"""
from __future__ import annotations

from dataclasses import dataclass

from .catalog import NodeTypeRegistry
from .categories import SetProperty
from .errors import ValidationError
from .graph import GraphNode

MAX_TITLE_CHARS = 120


@dataclass(frozen=True, slots=True)
class RenamePolicy:
    """Plans a rename. Pure — the repository performs it."""

    registry: NodeTypeRegistry
    max_chars: int = MAX_TITLE_CHARS

    def property_for(self, node: GraphNode) -> str | None:
        """Which property holds this node's override, if it may be renamed."""
        for label in node.labels:
            node_type = self.registry.get(label)
            if node_type is not None and node_type.renamable:
                return node_type.rename_prop
        return None

    def current(self, node: GraphNode) -> str | None:
        prop = self.property_for(node)
        value = node.props.get(prop) if prop else None
        return str(value) if value else None

    def plan(self, node: GraphNode, title: str | None) -> SetProperty:
        prop = self.property_for(node)
        if prop is None:
            allowed = ", ".join(f"{t.display.lower()}s" for t in self.registry.renamable_types)
            raise ValidationError(
                f"only {allowed} can be renamed" if allowed else "nothing can be renamed",
                detail={"labels": list(node.labels)},
            )

        cleaned = " ".join((title or "").split())  # a title never wraps
        if not cleaned:
            # Clearing the override restores the transcript-derived title.
            return SetProperty(prop, None)
        if len(cleaned) > self.max_chars:
            raise ValidationError(
                f"a name may be at most {self.max_chars} characters",
                detail={"length": len(cleaned)},
            )
        return SetProperty(prop, cleaned)
