"""The node-type catalog — one declaration per kind of thing in the graph.

This is the Open/Closed seam of the whole system. Before it existed, adding a
knowledge type (say `:Insight`) meant editing at least six places: the label
precedence tuple, the `_name()` if-chain, the knowledge Cypher predicate, the
re-category slot table, the colour map in the HTML, and the legend. Now it is
*one* `NodeType(...)` entry — the API, the Cypher predicates, the presenter and
the React client all read their behaviour from this registry, and the client
gets it over the wire via `GET /api/meta/node-types`.

Three roles are declared per type:

  presentation — display name, colour, shape, how to title an instance
  membership   — is this part of the knowledge subgraph, and under what filter
  shape        — which properties carry the title / why / body slots, which is
                 what makes re-categorizing content-preserving
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Iterable, Mapping, Sequence

if TYPE_CHECKING:  # avoids a cycle: graph.py has no knowledge of the catalog
    from .graph import SubgraphSpec

# Containment edges: their meaning is obvious from the layout, so labelling them
# on the canvas is noise. Declared here because it is a property of the model,
# not of any one renderer.
STRUCTURAL_EDGES: tuple[str, ...] = (
    "IN_PROJECT", "IN_SESSION", "REPLY_TO", "NEXT", "TOUCHED", "MENTIONED_IN",
)

# The three slots every knowledge type expresses under its own property names.
# Re-categorizing is "move the slots", not "rename some fields".
SLOT_TITLE = "title"
SLOT_WHY = "why"
SLOT_BODY = "body"
SLOTS: tuple[str, ...] = (SLOT_TITLE, SLOT_WHY, SLOT_BODY)


@dataclass(frozen=True, slots=True)
class SlotBinding:
    """Where a slot lives on a given node type, and how it is stored."""

    prop: str
    multi: bool = False  # True -> stored as a Neo4j list


@dataclass(frozen=True, slots=True)
class NodeType:
    """Everything the system needs to know about one kind of node."""

    label: str                       # the Neo4j label
    display: str                     # what a human calls it ("How-to")
    color: str                       # shared with the UI — one palette, one place
    rank: int                        # precedence when a node carries several labels
    title_props: tuple[str, ...] = ()      # first non-empty wins as the display name
    title_prefix: str = ""                 # e.g. "Fix: "
    title_prefix_prop: str | None = None   # a property that prefixes instead ("user: …")
    title_max: int = 80                    # titles are labels, not content
    body_props: tuple[str, ...] = ()       # card snippet source, in priority order
    shape: str = "ellipse"                 # cytoscape node shape
    size: int = 18                         # cytoscape node diameter
    is_knowledge: bool = False             # belongs to the knowledge subgraph
    knowledge_filter: str | None = None    # extra Cypher predicate, `{n}` = the variable
    slots: Mapping[str, SlotBinding] = field(default_factory=dict)
    # A property holding a user-supplied display title. It is deliberately NOT
    # the property the ingester writes: the backfill overwrites its own fields on
    # every run, so an override stored there would vanish on the next re-ingest.
    rename_prop: str | None = None
    fallback_title: str = "node"

    @property
    def recategorizable(self) -> bool:
        """A type can be swapped for another only if its content is slot-mapped."""
        return bool(self.slots)

    @property
    def renamable(self) -> bool:
        return self.rename_prop is not None

    def title(self, props: Mapping[str, object], *, truncate: bool = True) -> str:
        """The display name for an instance.

        `truncate=False` returns the same name at full length. A canvas label
        has to be short or it swamps the node it belongs to; a panel heading, a
        tooltip and the box you rename in must show the whole thing — the same
        rule, two lengths, rather than two rules.
        """
        prefix = self.title_prefix
        if self.title_prefix_prop:
            lead = props.get(self.title_prefix_prop)
            if lead:
                prefix = f"{lead}: "
        for prop in self.title_props:
            value = props.get(prop)
            text = ""
            if isinstance(value, str):
                text = " ".join(value.split())  # a title never wraps
            elif isinstance(value, (list, tuple)) and value:
                text = " ".join(str(value[0]).split())
            if text:
                if truncate and len(text) > self.title_max:
                    text = text[: self.title_max - 1].rstrip() + "…"
                return prefix + text
        return (prefix or "") + self.fallback_title

    def body(self, props: Mapping[str, object]) -> str:
        for prop in self.body_props:
            value = props.get(prop)
            if isinstance(value, str) and value.strip():
                return value
            if isinstance(value, (list, tuple)) and value:
                return "\n".join(str(v) for v in value)
        return ""


class NodeTypeRegistry:
    """Lookup + derived views over the catalog (Registry pattern).

    Consumers ask questions ("what type is this node?", "what Cypher selects the
    knowledge subgraph?") instead of hard-coding label names, so a new entry is
    picked up everywhere at once.
    """

    def __init__(self, types: Iterable[NodeType]):
        self._types: tuple[NodeType, ...] = tuple(sorted(types, key=lambda t: t.rank))
        self._by_label: dict[str, NodeType] = {t.label: t for t in self._types}

    def __iter__(self):
        return iter(self._types)

    @property
    def all(self) -> tuple[NodeType, ...]:
        return self._types

    def get(self, label: str) -> NodeType | None:
        return self._by_label.get(label)

    def resolve(self, labels: Sequence[str]) -> NodeType:
        """The most specific declared type among a node's labels.

        Unknown labels degrade gracefully into a synthetic type rather than
        raising — the graph is allowed to contain things we haven't declared.
        """
        for candidate in self._types:  # already sorted by rank
            if candidate.label in labels:
                return candidate
        label = labels[0] if labels else "Node"
        return NodeType(label=label, display=label, color="#888888", rank=10_000)

    # ---- derived views ----
    @property
    def knowledge_types(self) -> tuple[NodeType, ...]:
        return tuple(t for t in self._types if t.is_knowledge)

    @property
    def renamable_types(self) -> tuple[NodeType, ...]:
        return tuple(t for t in self._types if t.renamable)

    @property
    def categories(self) -> tuple[str, ...]:
        """Labels an item may be re-categorized between."""
        return tuple(t.label for t in self._types if t.recategorizable)

    def knowledge_predicate(self, var: str = "n") -> str:
        """Cypher selecting the knowledge subgraph, built from the catalog.

        Emitting this instead of a hand-written constant is what keeps the
        `/api/knowledge` query honest when a type is added or removed.
        """
        clauses = []
        for t in self.knowledge_types:
            clause = f"{var}:{t.label}"
            if t.knowledge_filter:
                clause = f"({clause} AND {t.knowledge_filter.format(n=var)})"
            clauses.append(clause)
        return "(" + " OR ".join(clauses) + ")"

    def rename_predicate(self, var: str = "n") -> str:
        """Cypher selecting nodes a human has renamed by hand.

        Rendered from the catalog so that declaring a new renamable type also
        makes the reset warning count it — the one place that has to know what
        a wipe-and-rebuild would throw away.
        """
        clauses = [
            f"({var}:{t.label} AND {var}.{t.rename_prop} IS NOT NULL)"
            for t in self.renamable_types
        ]
        return "(" + " OR ".join(clauses) + ")" if clauses else "false"

    def subgraph_spec(self) -> "SubgraphSpec":
        """The knowledge subgraph, expressed for the three variables a query needs."""
        from .graph import SubgraphSpec

        return SubgraphSpec(
            node=self.knowledge_predicate("n"),
            source=self.knowledge_predicate("a"),
            target=self.knowledge_predicate("b"),
        )

    def priority_case(self, var: str = "m") -> str:
        """Cypher CASE ranking neighbours so expansion surfaces the good stuff first."""
        arms = " ".join(f"WHEN {var}:{t.label} THEN {i}" for i, t in enumerate(self._types))
        return f"CASE {arms} ELSE {len(self._types)} END"


# --------------------------------------------------------------------------
# The catalog itself. Adding a node type is a single entry here.
# --------------------------------------------------------------------------
CATALOG = NodeTypeRegistry([
    NodeType(
        label="Fix", display="Fix", color="#fc8181", rank=0,
        title_props=("problem", "id"), title_prefix="Fix: ",
        body_props=("fix", "rootCause"),
        shape="round-rectangle", size=30, is_knowledge=True,
        slots={
            SLOT_TITLE: SlotBinding("problem"),
            SLOT_WHY: SlotBinding("rootCause"),
            SLOT_BODY: SlotBinding("fix"),
        },
        fallback_title="fix",
    ),
    NodeType(
        label="Decision", display="Decision", color="#ed8936", rank=1,
        title_props=("statement", "id"), title_prefix="Decision: ",
        body_props=("rationale", "alternatives"),
        shape="round-rectangle", size=30, is_knowledge=True,
        slots={
            SLOT_TITLE: SlotBinding("statement"),
            SLOT_WHY: SlotBinding("rationale"),
            SLOT_BODY: SlotBinding("alternatives", multi=True),
        },
        fallback_title="decision",
    ),
    NodeType(
        label="Procedure", display="How-to", color="#38b2ac", rank=2,
        title_props=("task", "id"), title_prefix="How-to: ",
        body_props=("steps", "gotchas"),
        shape="round-rectangle", size=30, is_knowledge=True,
        slots={
            SLOT_TITLE: SlotBinding("task"),
            SLOT_WHY: SlotBinding("gotchas", multi=True),
            SLOT_BODY: SlotBinding("steps", multi=True),
        },
        fallback_title="procedure",
    ),
    NodeType(
        label="Note", display="Note", color="#ed64a6", rank=3,
        title_props=("title", "id"), title_prefix="Note: ",
        body_props=("content",),
        shape="round-rectangle", size=30, is_knowledge=True,
        slots={
            SLOT_TITLE: SlotBinding("title"),
            SLOT_BODY: SlotBinding("content"),
        },
        fallback_title="note",
    ),
    NodeType(
        label="Finding", display="Finding", color="#f6c453", rank=4,
        title_props=("statement",), body_props=("note",),
        shape="round-rectangle", size=26, is_knowledge=True,
        fallback_title="finding",
    ),
    NodeType(
        label="Query", display="Query", color="#4fd1d1", rank=5,
        title_props=("name", "id"), body_props=("note", "sql"),
        shape="diamond", size=20, is_knowledge=True,
        fallback_title="query",
    ),
    NodeType(
        label="Project", display="Project", color="#e0857b", rank=6,
        # `displayName` first, for the same reason a session has `displayTitle`:
        # `name` is derived from the working directory on every ingest.
        title_props=("displayName", "name", "paths"), title_max=60,
        rename_prop="displayName",
        body_props=("paths",),
        shape="ellipse", size=30,
        fallback_title="project",
    ),
    NodeType(
        label="Session", display="Session", color="#6ea8fe", rank=7,
        # `displayTitle` first: a session's title is derived from its transcript,
        # and a human who renames it means it.
        title_props=("displayTitle", "title", "id"), title_max=60,
        rename_prop="displayTitle",
        shape="ellipse", size=22, fallback_title="session",
    ),
    NodeType(
        label="Entity", display="Entity", color="#b794f6", rank=8,
        title_props=("name", "canonicalId"), body_props=("note",),
        shape="ellipse", size=18, is_knowledge=True,
        # file entities are provenance, not knowledge — they'd swamp the view
        knowledge_filter="coalesce({n}.kind,'') <> 'file'",
        fallback_title="entity",
    ),
    NodeType(
        label="Message", display="Message", color="#4fd1a5", rank=9,
        title_props=("text",), title_prefix_prop="role", title_max=70,
        body_props=("text",), shape="ellipse", size=18,
        fallback_title="message",
    ),
])
