"""The re-categorization rules — pure domain, no database.

This is the payoff of keeping policies free of I/O: the interesting behaviour
(slot mapping, lossless round trips, which dimension applies to which node) is
testable at unit speed.
"""
from __future__ import annotations

import pytest

from src.domain.catalog import CATALOG
from src.domain.categories import (
    CARRIED_PROP,
    CategoryContext,
    KindCategoryPolicy,
    LabelCategoryPolicy,
    Relabel,
    SetProperty,
    SlotMapper,
    default_resolver,
)
from src.domain.errors import ValidationError
from src.domain.graph import GraphNode

FIX_PROPS = {
    "id": "fix-1",
    "problem": "the connector dies on a bad file",
    "rootCause": "no try/catch",
    "fix": "wrap it",
    "status": "designed",
}


def fix_node(**overrides) -> GraphNode:
    return GraphNode(id="n1", labels=("Fix", "Knowledge"), props={**FIX_PROPS, **overrides})


def apply(node: GraphNode, change: Relabel) -> GraphNode:
    props = dict(node.props)
    for key, value in change.props.items():
        if value is None:
            props.pop(key, None)
        else:
            props[key] = value
    labels = [l for l in node.labels if l != change.old_label] + [change.new_label]
    return GraphNode(id=node.id, labels=tuple(labels), props=props)


class TestSlotMapping:
    def test_moves_content_onto_the_target_shape(self):
        policy = LabelCategoryPolicy(CATALOG)
        change = policy.plan(fix_node(), "Procedure")

        assert isinstance(change, Relabel)
        assert change.new_label == "Procedure"
        assert change.props["task"] == FIX_PROPS["problem"]
        assert change.props["steps"] == [FIX_PROPS["fix"]]
        assert change.props["gotchas"] == [FIX_PROPS["rootCause"]]
        # the old shape's property names are retired
        assert change.props["problem"] is None
        assert change.props["fix"] is None

    def test_parks_a_slot_the_target_has_no_room_for(self):
        policy = LabelCategoryPolicy(CATALOG)
        change = policy.plan(fix_node(), "Note")

        assert change.props["title"] == FIX_PROPS["problem"]
        assert change.props["content"] == FIX_PROPS["fix"]
        # a Note has no "why" — it is kept rather than dropped
        assert change.props[CARRIED_PROP] == [f"why: {FIX_PROPS['rootCause']}"]

    @pytest.mark.parametrize(
        "route",
        [
            ("Note", "Fix"),
            ("Decision", "Fix"),
            ("Procedure", "Fix"),
            ("Note", "Decision", "Procedure", "Fix"),
            ("Procedure", "Note", "Decision", "Fix"),
        ],
    )
    def test_round_trips_without_losing_content(self, route):
        policy = LabelCategoryPolicy(CATALOG)
        node = fix_node()
        for target in route:
            node = apply(node, policy.plan(node, target))

        assert node.props["problem"] == FIX_PROPS["problem"]
        assert node.props["rootCause"] == FIX_PROPS["rootCause"]
        assert node.props["fix"] == FIX_PROPS["fix"]
        assert node.props["status"] == FIX_PROPS["status"]  # untouched throughout
        assert node.props.get(CARRIED_PROP) is None

    def test_list_and_string_slots_convert_both_ways(self):
        mapper = SlotMapper()
        assert mapper.coerce("a\nb", multi=True) == ["a", "b"]
        assert mapper.coerce(["a", "b"], multi=False) == "a\nb"
        assert mapper.coerce("", multi=True) == []

    def test_empty_slots_are_not_carried(self):
        policy = LabelCategoryPolicy(CATALOG)
        change = policy.plan(fix_node(rootCause=""), "Note")
        assert change.props[CARRIED_PROP] is None


class TestPolicySelection:
    def test_entity_uses_the_kind_dimension(self):
        node = GraphNode(id="e", labels=("Entity",), props={"kind": "system"})
        resolver = default_resolver(CATALOG)
        state = resolver.describe(node, CategoryContext(entity_kinds=("system", "queue")))

        assert state.dimension == "kind"
        assert state.current == "system"
        assert state.allows_new is True
        assert [o.value for o in state.options] == ["queue", "system"]

    def test_knowledge_item_uses_the_label_dimension(self):
        state = default_resolver(CATALOG).describe(fix_node(), CategoryContext())
        assert state.dimension == "label"
        assert state.current == "Fix"
        assert [o.value for o in state.options] == list(CATALOG.categories)
        assert state.allows_new is False

    def test_finding_has_no_editable_category(self):
        node = GraphNode(id="f", labels=("Finding",), props={})
        state = default_resolver(CATALOG).describe(node, CategoryContext())

        assert state.editable is False
        assert state.dimension == "none"
        assert state.reason

    def test_planning_a_change_for_an_uneditable_item_is_rejected(self):
        node = GraphNode(id="f", labels=("Finding",), props={})
        with pytest.raises(ValidationError):
            default_resolver(CATALOG).plan(node, "Note")


class TestKindValidation:
    def test_normalises_case_and_whitespace(self):
        node = GraphNode(id="e", labels=("Entity",), props={})
        change = KindCategoryPolicy().plan(node, "  Data Store ")
        assert change == SetProperty("kind", "data store")

    @pytest.mark.parametrize("bad", ["", "  ", "nope!", "-leading", "x" * 41, "a/b"])
    def test_rejects_malformed_kinds(self, bad):
        node = GraphNode(id="e", labels=("Entity",), props={})
        with pytest.raises(ValidationError):
            KindCategoryPolicy().plan(node, bad)

    def test_rejects_an_unknown_target_label(self):
        with pytest.raises(ValidationError, match="must be one of"):
            LabelCategoryPolicy(CATALOG).plan(fix_node(), "Finding")
