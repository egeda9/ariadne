"""Windsurf / Cascade transcripts — **not yet readable**.

This source exists but does not parse anything, on purpose.

Windsurf is a VS Code fork whose Cascade history is kept in editor storage
rather than plain transcript files, and the product has since been folded into
Cognition's Devin desktop app — the `windsurf` binary on this machine is a
symlink to `devin-desktop`. Its on-disk schema was not available to inspect, and
a parser written against a guessed schema is worse than none: it reports success
while importing nothing.

So instead of a fake reader, this is a *locator*. It looks in the places
Windsurf-family apps keep state and reports what it finds, which is exactly the
information needed to write the real parser. Point the UI or
`python -m src.interfaces.cli sources` at it and send the output.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Mapping, Sequence

from ...domain.errors import ValidationError

AGENT = "windsurf"
LABEL = "Windsurf / Cascade"

#: Places the Windsurf family has kept per-user state. Checked in order.
CANDIDATE_DIRS = (
    "~/.codeium/windsurf",
    "~/.windsurf",
    "~/.config/Windsurf",
    "~/.config/windsurf",
    "~/.config/devin-desktop",
    "~/.local/share/windsurf",
    "~/Library/Application Support/Windsurf",
)

#: What a conversation store tends to look like once you find the directory.
INTERESTING = ("*.jsonl", "*.json", "*.vscdb", "*.sqlite", "*.sqlite3", "*.db")


def locate(extra: str | None = None) -> list[Path]:
    """Every candidate directory that actually exists."""
    specs = [extra] if extra else list(CANDIDATE_DIRS)
    found = []
    for spec in specs:
        if not spec:
            continue
        path = Path(os.path.expanduser(spec))
        if path.is_dir():
            found.append(path)
    return found


def inventory(root: Path, limit: int = 25) -> list[str]:
    """A sample of files that might hold conversations, relative to `root`."""
    hits: list[str] = []
    for pattern in INTERESTING:
        for path in sorted(root.rglob(pattern)):
            hits.append(f"{path.relative_to(root)}  ({path.stat().st_size:,} bytes)")
            if len(hits) >= limit:
                return hits
    return hits


class WindsurfSource:
    agent = AGENT
    label = LABEL
    #: The registry and the UI read this to show the source as present but
    #: not yet usable, rather than hiding it and looking like an oversight.
    supported = False
    reason = (
        "Windsurf stores Cascade history in editor storage, not transcript files, "
        "and its schema has not been confirmed. Run "
        "`python -m src.interfaces.cli sources --probe windsurf` and share the "
        "output (or a sample file) to have this implemented."
    )

    def __init__(self, settings, directory: str | None = None):
        self._settings = settings
        self._spec = directory or getattr(settings, "windsurf_dir_spec", None)
        self.files_read = 0
        self.unparsed_lines = 0

    @property
    def roots(self) -> list[Path]:
        return locate(self._spec)

    def available(self) -> bool:
        """False regardless of what is on disk: nothing can be read yet.

        `probe()` is how you find out whether there is data waiting.
        """
        return False

    def describe(self) -> str:
        roots = self.roots
        if not roots:
            return "no Windsurf data directory found"
        return f"found {len(roots)} candidate director(ies), format unsupported"

    def probe(self) -> dict[str, Any]:
        """What is actually on disk, so the parser can be written against it."""
        return {
            "agent": AGENT,
            "searched": [os.path.expanduser(s) for s in (
                [self._spec] if self._spec else list(CANDIDATE_DIRS)
            )],
            "found": {str(root): inventory(root) for root in self.roots},
        }

    def read(self) -> tuple[Mapping[str, Any], Sequence[Any]]:
        raise ValidationError(self.reason, detail={"agent": AGENT})
