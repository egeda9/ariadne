"""Which messages are worth surfacing.

The provenance layer stores every message verbatim — that is its job, and the
thread DAG depends on it. But most messages are not *content*: tool-result
boilerplate, bare paths, grep fragments, one-line narration. Showing them
crowds out the messages that actually say something.

So the filter lives at *retrieval*, not at ingestion: nothing is discarded, and
one specification defines "substantive" for expansion, search and embedding
alike. Tuned against a real 3,300-message graph, where the shape was:

    <30 chars   102   ┐
    30-59       333   ├ 862 messages (26%) — overwhelmingly noise
    60-119      427   ┘
    120-299     760   ┐ substantive
    300+       1715   ┘

Length alone is not enough: `<command-name>/exit</command-name>` and
`File created successfully at: …` are both long and both worthless. Hence the
two marker lists.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

# Boilerplate that *begins* a message. Matched as a prefix so a message that
# merely quotes one of these phrases mid-discussion is not lost.
NOISE_PREFIXES: tuple[str, ...] = (
    "(Bash completed with no output)",
    "No response requested.",
    "File created successfully at:",
    "The file ",  # "The file … has been updated successfully."
    "Caveat:",
    "[Request interrupted",
    "Result of calling the",
)

# Wrapper tags, which can appear anywhere in a message and always mean plumbing.
NOISE_MARKERS: tuple[str, ...] = (
    "<command-name>",
    "<local-command-stdout>",
    "<local-command-stderr>",
    "<system-reminder>",
)

# Machine output has a shape prose doesn't: a wall of lines that each start with
# an absolute path (glob/find results) or a line number (grep results). One such
# line inside an explanation is normal; a message that is *mostly* them is a
# tool dump wearing a message's clothes, and length alone will never catch it.
_DUMP_LINE = re.compile(r"^(/\S|\d+[:\t])")
_DUMP_LINE_CYPHER = "trim(l) STARTS WITH '/' OR trim(l) =~ '^\\\\d+[:\\t].*'"


def _cypher_list(values: tuple[str, ...]) -> str:
    """Render a Cypher string list. Values are config, never request input."""
    return "[" + ", ".join("'" + v.replace("\\", "\\\\").replace("'", "\\'") + "'" for v in values) + "]"


@dataclass(frozen=True, slots=True)
class MessageQuality:
    """A Specification: substantive enough to show a human?

    Exposes the same rule twice — as Python for in-process checks and tests, and
    as Cypher for the store to apply where the data lives. Keeping both on one
    object is what stops the two drifting apart.
    """

    min_chars: int = 120
    prefixes: tuple[str, ...] = field(default_factory=lambda: NOISE_PREFIXES)
    markers: tuple[str, ...] = field(default_factory=lambda: NOISE_MARKERS)
    #: Reject once this fraction of a message's lines look like machine output.
    dump_ratio: float = 0.5

    def is_substantive(self, text: str | None) -> bool:
        if not text:
            return False
        stripped = text.strip()
        if len(stripped) < self.min_chars:
            return False
        if any(stripped.startswith(prefix) for prefix in self.prefixes):
            return False
        if any(marker in stripped for marker in self.markers):
            return False

        # `dump_ratio = 0` disables the rule, matching what `predicate()` emits.
        if self.dump_ratio > 0:
            lines = [line.strip() for line in stripped.splitlines() if line.strip()]
            if lines:
                dumps = sum(1 for line in lines if _DUMP_LINE.match(line))
                if dumps >= self.dump_ratio * len(lines):
                    return False
        return True

    def predicate(self, var: str = "m") -> str:
        """Cypher for the same rule, applied to a `:Message` variable."""
        clauses = [
            f"{var}.text IS NOT NULL",
            f"size(trim({var}.text)) >= {int(self.min_chars)}",
        ]
        if self.prefixes:
            clauses.append(
                f"none(p IN {_cypher_list(self.prefixes)} WHERE trim({var}.text) STARTS WITH p)"
            )
        if self.markers:
            clauses.append(
                f"none(k IN {_cypher_list(self.markers)} WHERE {var}.text CONTAINS k)"
            )
        if self.dump_ratio > 0:
            # The list comprehensions are repeated because a WHERE predicate has
            # nowhere to bind an intermediate — this is generated code, and the
            # readable version lives in `is_substantive` above.
            lines = f"[l IN split({var}.text, '\\n') WHERE trim(l) <> '']"
            dumps = (
                f"[l IN split({var}.text, '\\n') "
                f"WHERE trim(l) <> '' AND ({_DUMP_LINE_CYPHER})]"
            )
            clauses.append(
                f"(size({lines}) = 0 OR size({dumps}) < {self.dump_ratio} * size({lines}))"
            )
        return "(" + " AND ".join(clauses) + ")"

    def applies_to(self, var: str = "m") -> str:
        """Same rule, but only constraining nodes that are actually Messages."""
        return f"(NOT {var}:Message OR {self.predicate(var)})"
