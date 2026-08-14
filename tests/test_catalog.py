"""The catalog, and the Open/Closed claim made for it.

The last test is the important one: adding a node type must not require editing
the knowledge predicate, the presenter, or the API — so the test adds one and
asserts everything downstream picks it up.
"""
from __future__ import annotations

from src.domain.catalog import CATALOG, NodeType, NodeTypeRegistry, SlotBinding
from src.domain.graph import GraphNode
from src.domain.presentation import NodePresenter


class TestRegistry:
    def test_resolves_the_most_specific_label(self):
        assert CATALOG.resolve(["Knowledge", "Fix"]).label == "Fix"
        assert CATALOG.resolve(["Entity"]).label == "Entity"

    def test_unknown_labels_degrade_instead_of_raising(self):
        resolved = CATALOG.resolve(["Sasquatch"])
        assert resolved.label == "Sasquatch"
        assert resolved.color  # a usable default, not an exception

    def test_categories_are_exactly_the_slot_mapped_types(self):
        assert CATALOG.categories == ("Fix", "Decision", "Procedure", "Note")

    def test_knowledge_predicate_covers_every_knowledge_type(self):
        predicate = CATALOG.knowledge_predicate("n")
        for node_type in CATALOG.knowledge_types:
            assert f"n:{node_type.label}" in predicate
        # provenance-only types stay out
        assert "n:Message" not in predicate
        # and Entity carries its filter
        assert "coalesce(n.kind,'') <> 'file'" in predicate

    def test_subgraph_spec_renders_each_variable(self):
        spec = CATALOG.subgraph_spec()
        assert "n:Fix" in spec.node
        assert "a:Fix" in spec.source
        assert "b:Fix" in spec.target


class TestTitles:
    def test_uses_the_first_non_empty_title_property(self):
        fix = CATALOG.get("Fix")
        assert fix.title({"problem": "it broke"}) == "Fix: it broke"
        assert fix.title({"id": "fix-7"}) == "Fix: fix-7"
        assert fix.title({}) == "Fix: fix"

    def test_collapses_whitespace_and_truncates(self):
        title = CATALOG.get("Fix").title({"problem": "a\n b   c" + "!" * 200})
        assert "\n" not in title
        assert title.endswith("…")
        assert len(title) <= len("Fix: ") + CATALOG.get("Fix").title_max

    def test_message_titles_are_prefixed_by_role(self):
        assert CATALOG.get("Message").title({"role": "user", "text": "hi"}) == "user: hi"

    def test_the_full_title_is_the_same_name_uncut(self):
        """A heading and a rename box must never show — or save — the '…'."""
        long_ask = "add the ability to change the category of an item " * 4
        session = CATALOG.get("Session")

        short = session.title({"title": long_ask})
        full = session.title({"title": long_ask}, truncate=False)

        assert short.endswith("…") and len(short) <= session.title_max
        assert full == " ".join(long_ask.split())
        assert not full.endswith("…")

    def test_a_short_title_is_identical_either_way(self):
        session = CATALOG.get("Session")
        assert session.title({"title": "Sprint 12"}) == session.title(
            {"title": "Sprint 12"}, truncate=False
        )


class TestPresenter:
    def test_strips_embeddings_and_truncates_long_text(self):
        presenter = NodePresenter(CATALOG)
        node = presenter.node(
            GraphNode(
                id="m",
                labels=("Message",),
                props={"role": "user", "text": "x" * 900, "embedding": [0.1] * 768},
            )
        )
        assert "embedding" not in node.props
        assert len(node.props["text"]) == 401  # 400 + the ellipsis
        assert node.type == "Message"
        assert node.name.startswith("user: ")

    def test_presents_both_the_short_name_and_the_full_one(self):
        presenter = NodePresenter(CATALOG)
        ask = "add the ability to change or update the category of an item in place"
        node = presenter.node(GraphNode(id="s", labels=("Session",), props={"title": ask}))

        assert node.name.endswith("…")     # the canvas gets a label
        assert node.full_name == ask       # everything else gets the name


class TestOpenForExtension:
    """Declaring a type is the only edit a new knowledge kind should need."""

    def test_a_new_type_flows_through_predicate_presenter_and_categories(self):
        insight = NodeType(
            label="Insight",
            display="Insight",
            color="#abcdef",
            rank=2,
            title_props=("summary",),
            title_prefix="Insight: ",
            body_props=("detail",),
            is_knowledge=True,
            slots={
                "title": SlotBinding("summary"),
                "body": SlotBinding("detail"),
            },
        )
        extended = NodeTypeRegistry([*CATALOG.all, insight])

        # membership: the knowledge query picks it up
        assert "n:Insight" in extended.knowledge_predicate("n")
        # categories: it becomes a re-category target with no other change
        assert "Insight" in extended.categories
        # presentation: it titles itself correctly
        presented = NodePresenter(extended).node(
            GraphNode(id="i", labels=("Insight",), props={"summary": "queues drain late"})
        )
        assert presented.type == "Insight"
        assert presented.name == "Insight: queues drain late"

    def test_content_maps_into_the_new_type(self):
        from src.domain.categories import LabelCategoryPolicy

        insight = NodeType(
            label="Insight", display="Insight", color="#abcdef", rank=2,
            is_knowledge=True,
            slots={"title": SlotBinding("summary"), "body": SlotBinding("detail")},
        )
        extended = NodeTypeRegistry([*CATALOG.all, insight])
        node = GraphNode(
            id="n",
            labels=("Fix",),
            props={"problem": "p", "rootCause": "r", "fix": "f"},
        )
        change = LabelCategoryPolicy(extended).plan(node, "Insight")

        assert change.props["summary"] == "p"
        assert change.props["detail"] == "f"
        assert change.props["carried"] == ["why: r"]
