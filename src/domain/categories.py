"""Re-categorizing an item — as a Strategy, not an if-chain.

"Category" means two different things in this graph, and pretending otherwise is
what makes this code rot:

  * for Fix / Decision / Procedure / Note the category IS the node label;
  * for an Entity it is the free-form `kind` property.

Each reading gets a `CategoryPolicy`. A resolver picks the first policy that
handles a node (Chain of Responsibility), so a third reading — say a status
lifecycle on Findings — is a new class, not a new branch in an existing one.

Policies are pure: they *plan* a change (`Relabel` / `SetProperty`) and the
repository executes it. That keeps the interesting logic — content-preserving
slot mapping — testable without a database.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Mapping, Protocol, Sequence, runtime_checkable

from .catalog import SLOTS, NodeType, NodeTypeRegistry
from .errors import ValidationError
from .graph import GraphNode

# Where slots with no home in the current shape are parked. Keeping them on the
# node (rather than folding them into the body) is what makes re-categorizing
# round-trip losslessly.
CARRIED_PROP = "carried"

# Set when a human changes an item's category. Without it a re-categorized item
# is indistinguishable from one that was ingested that way, so the reset warning
# could not tell you what you were about to lose.
RECATEGORIZED_PROP = "recategorized"

_KIND_RE = re.compile(r"[a-z0-9][a-z0-9 _-]{0,39}")


# ---------------------------------------------------------------- change plans
@dataclass(frozen=True, slots=True)
class Relabel:
    """Swap one label for another and patch properties. `None` = remove."""

    old_label: str
    new_label: str
    props: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class SetProperty:
    prop: str
    value: Any


CategoryChange = Relabel | SetProperty


# ------------------------------------------------------------------ view model
@dataclass(frozen=True, slots=True)
class CategoryOption:
    value: str
    display: str
    color: str | None = None


@dataclass(frozen=True, slots=True)
class CategoryState:
    """What the UI needs to render (and reason about) the category control."""

    editable: bool
    dimension: str                       # "label" | "kind" | "none"
    current: str | None = None
    options: tuple[CategoryOption, ...] = ()
    allows_new: bool = False             # free-form vocabulary (entity kinds)
    reason: str | None = None            # why it is not editable


@dataclass(frozen=True, slots=True)
class CategoryContext:
    """Runtime vocabulary a policy may need but must not fetch itself."""

    entity_kinds: tuple[str, ...] = ()


# --------------------------------------------------------------- slot mapping
class SlotMapper:
    """Moves content between two knowledge shapes without losing any of it.

    Both shapes describe the same three slots (title / why / body) under
    different property names, so a re-category is a slot move. A slot the target
    shape has no room for (a Note has no "why") is parked on `carried` and
    restored the moment a shape with that slot comes back.
    """

    @staticmethod
    def coerce(value: Any, multi: bool) -> Any:
        if multi:
            if isinstance(value, (list, tuple)):
                return list(value)
            return [line for line in str(value).split("\n") if line.strip()]
        if isinstance(value, (list, tuple)):
            return "\n".join(str(v) for v in value)
        return str(value)

    def patch(self, source: NodeType, target: NodeType, props: Mapping[str, Any]) -> dict[str, Any]:
        """Property patch moving `props` from the source shape to the target."""
        values: dict[str, Any] = {}
        for slot in SLOTS:
            binding = source.slots.get(slot)
            if binding is None:
                continue
            value = props.get(binding.prop)
            if value is None or value == "" or value == []:
                continue
            values[slot] = value

        for entry in props.get(CARRIED_PROP) or ():  # parked by an earlier move
            slot, _, text = str(entry).partition(": ")
            if slot in SLOTS and slot not in values:
                values[slot] = text

        patch: dict[str, Any] = {}
        parked: list[str] = []
        for slot in SLOTS:
            if slot not in values:
                continue
            binding = target.slots.get(slot)
            if binding is None:
                parked.append(f"{slot}: {self.coerce(values[slot], multi=False)}")
            else:
                patch[binding.prop] = self.coerce(values[slot], binding.multi)

        patch[CARRIED_PROP] = parked or None
        for binding in source.slots.values():  # retire the old shape's property names
            patch.setdefault(binding.prop, None)
        return patch


# -------------------------------------------------------------------- policies
@runtime_checkable
class CategoryPolicy(Protocol):
    """One way of answering "what category is this, and what else could it be?"."""

    dimension: str

    def handles(self, node: GraphNode) -> bool: ...

    def describe(self, node: GraphNode, ctx: CategoryContext) -> CategoryState: ...

    def plan(self, node: GraphNode, target: str) -> CategoryChange: ...


class LabelCategoryPolicy:
    """Knowledge items whose category is their label."""

    dimension = "label"

    def __init__(self, registry: NodeTypeRegistry, mapper: SlotMapper | None = None):
        self._registry = registry
        self._mapper = mapper or SlotMapper()

    def _type_of(self, node: GraphNode) -> NodeType | None:
        for label in node.labels:
            node_type = self._registry.get(label)
            if node_type is not None and node_type.recategorizable:
                return node_type
        return None

    def handles(self, node: GraphNode) -> bool:
        return self._type_of(node) is not None

    def describe(self, node: GraphNode, ctx: CategoryContext) -> CategoryState:
        current = self._type_of(node)
        options = tuple(
            CategoryOption(t.label, t.display, t.color)
            for t in self._registry.all
            if t.recategorizable
        )
        return CategoryState(
            editable=True,
            dimension=self.dimension,
            current=current.label if current else None,
            options=options,
        )

    def plan(self, node: GraphNode, target: str) -> CategoryChange:
        source = self._type_of(node)
        if source is None:  # pragma: no cover - guarded by handles()
            raise ValidationError("this item has no label-based category")
        destination = self._registry.get(target)
        if destination is None or not destination.recategorizable:
            allowed = ", ".join(self._registry.categories)
            raise ValidationError(f"category must be one of {allowed}")
        return Relabel(
            old_label=source.label,
            new_label=destination.label,
            props={
                **self._mapper.patch(source, destination, node.props),
                RECATEGORIZED_PROP: True,
            },
        )


class KindCategoryPolicy:
    """Entities, whose category is the free-form `kind` property."""

    dimension = "kind"
    prop = "kind"

    def handles(self, node: GraphNode) -> bool:
        return "Entity" in node.labels

    def describe(self, node: GraphNode, ctx: CategoryContext) -> CategoryState:
        current = node.props.get(self.prop) or None
        vocabulary = sorted({*ctx.entity_kinds, *(x for x in [current] if x)})
        return CategoryState(
            editable=True,
            dimension=self.dimension,
            current=current,
            options=tuple(CategoryOption(k, k) for k in vocabulary),
            allows_new=True,
        )

    def plan(self, node: GraphNode, target: str) -> CategoryChange:
        kind = target.strip().lower()
        if not _KIND_RE.fullmatch(kind):
            raise ValidationError(
                "kind must be 1-40 characters: letters, digits, space, underscore or dash"
            )
        return SetProperty(self.prop, kind)


class CategoryResolver:
    """Picks the policy that applies to a node; `None` means "not editable"."""

    def __init__(self, policies: Sequence[CategoryPolicy]):
        self._policies = tuple(policies)

    def policy_for(self, node: GraphNode) -> CategoryPolicy | None:
        return next((p for p in self._policies if p.handles(node)), None)

    def describe(self, node: GraphNode, ctx: CategoryContext) -> CategoryState:
        policy = self.policy_for(node)
        if policy is None:
            return CategoryState(
                editable=False,
                dimension="none",
                reason="this item's shape is its meaning — it has no editable category",
            )
        return policy.describe(node, ctx)

    def plan(self, node: GraphNode, target: str) -> CategoryChange:
        policy = self.policy_for(node)
        if policy is None:
            raise ValidationError(
                "this item has no editable category — only knowledge items "
                "(Fix/Decision/Procedure/Note) and entities do"
            )
        return policy.plan(node, target)


def default_resolver(registry: NodeTypeRegistry) -> CategoryResolver:
    """Composition helper: the policies this application ships with, in order."""
    return CategoryResolver([LabelCategoryPolicy(registry), KindCategoryPolicy()])
