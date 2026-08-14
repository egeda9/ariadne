"""A project: one name, many working directories.

Identity used to be the working directory — one `:Project` per `cwd`, MERGEd on
`path`. That reads the filesystem as if it were the org chart, and it splits a
project the moment the same repository lives in two places: a clone at
`~/work/graphrag` and the same code at `/mnt/backup/checkouts/graphrag`
became two projects, each holding half the history, neither one the answer to
"what have I done on graphrag?".

So identity is the *name*, normalised into a `key`, and the directories the work
happened in are a list on the node:

    (:Project {key: "graphrag", name: "graphrag",
               paths: ["/home/me/work/graphrag", "/mnt/backup/…/graphrag"]})

Two consequences worth stating out loud:

  * grouping is by key, so it survives a rename — `displayName` is a label a
    human chose, never the thing sessions attach to (see `renaming.py`);
  * two unrelated directories that happen to share a basename (`api`, `web`,
    `scripts`) will be grouped. That is the deliberate trade: within one
    organization a repeated project name almost always means the same project,
    and the paths list keeps the merge visible and reversible rather than
    silently lossy.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable, Sequence

from .errors import ValidationError
from .graph import GraphNode, NodeId

MAX_KEY_CHARS = 60

#: What a path with no usable name at all becomes.
UNKNOWN = "unknown"

#: Paths assigned to this project *by hand*. A path listed here is claimed: the
#: ingester routes it to this project whatever its name derives to, which is
#: what makes a manual grouping outlive `python backfill.py`. It is a subset of
#: `paths` — the ones the automatic rule would have put somewhere else.
PIN_PROP = "pinned"
PATHS_PROP = "paths"
KEY_PROP = "key"


def project_name(path: str | None) -> str:
    """The human name of a working directory: its last segment."""
    cleaned = (path or "").strip().rstrip("/")
    if not cleaned:
        return UNKNOWN
    return cleaned.rsplit("/", 1)[-1] or UNKNOWN


def project_key(name: str | None) -> str:
    """The grouping key for a project name.

    Case and punctuation are normalised so `GraphRAG`, `graph-rag` and
    `graph rag` land together; a name that normalises to nothing (all
    non-ASCII, say) falls back to its own lowercased text rather than to a
    shared constant, because grouping every such project into one bucket would
    be worse than not grouping them at all.
    """
    cleaned = " ".join((name or "").split())
    if not cleaned:
        return UNKNOWN
    slug = re.sub(r"[^a-z0-9]+", "-", cleaned.lower()).strip("-")[:MAX_KEY_CHARS].strip("-")
    return slug or cleaned.lower()[:MAX_KEY_CHARS]


# --------------------------------------------------------------------------
# Manual grouping: the override on top of the automatic rule
# --------------------------------------------------------------------------
# Grouping by name is a good guess, not a fact. Two directories called `api`
# are probably not one project; a project renamed on disk half-way through the
# year is one project under two names. Both cases need a human to say so, and
# what they say has to survive the next ingest — so an override is *stored*
# (`pinned`), never inferred, exactly like a renamed title.
#
# The unit of both operations is a path, because a path is what a session
# actually has. "Group these two projects" is "move every path of one onto the
# other"; "ungroup this directory" is "give this one path a project of its own".


@dataclass(frozen=True, slots=True)
class MergePlan:
    """Fold `source` into `target`. Every path moves, and moves *pinned* —
    otherwise the next ingest would re-derive the old key and rebuild the
    project the user just got rid of."""

    source: NodeId
    target: NodeId
    paths: tuple[str, ...]
    pinned: tuple[str, ...]
    #: Only for the message the caller shows.
    source_name: str
    target_name: str


@dataclass(frozen=True, slots=True)
class SplitPlan:
    """Lift one path out of a project into a new one of its own."""

    source: NodeId
    path: str
    #: What is left behind on the project the path is leaving.
    remaining_paths: tuple[str, ...]
    remaining_pinned: tuple[str, ...]
    #: The project being created. Its `key` is free by construction, and the
    #: path is pinned to it so the automatic rule cannot pull it back.
    key: str
    name: str


class GroupingPolicy:
    """Plans manual grouping. Pure — a repository performs the plan."""

    def paths_of(self, project: GraphNode) -> tuple[str, ...]:
        value = project.props.get(PATHS_PROP)
        if isinstance(value, (list, tuple)):
            return tuple(str(v) for v in value)
        return ()

    def pinned_of(self, project: GraphNode) -> tuple[str, ...]:
        value = project.props.get(PIN_PROP)
        if isinstance(value, (list, tuple)):
            return tuple(str(v) for v in value)
        return ()

    def _require_project(self, node: GraphNode, what: str) -> None:
        if "Project" not in node.labels:
            raise ValidationError(
                f"{what} is not a project", detail={"labels": list(node.labels)}
            )

    def plan_merge(self, source: GraphNode, target: GraphNode) -> MergePlan:
        self._require_project(source, "the project being grouped")
        self._require_project(target, "the project being grouped into")
        if source.id == target.id:
            raise ValidationError("a project cannot be grouped into itself")

        moving = self.paths_of(source)
        if not moving:
            raise ValidationError(
                "that project has no directories to move",
                detail={"project": source.name},
            )
        return MergePlan(
            source=source.id,
            target=target.id,
            paths=_sorted_union(self.paths_of(target), moving),
            pinned=_sorted_union(self.pinned_of(target), moving),
            source_name=source.name,
            target_name=target.name,
        )

    def plan_split(
        self, source: GraphNode, path: str, taken_keys: Iterable[str]
    ) -> SplitPlan:
        self._require_project(source, "the project being ungrouped")
        paths = self.paths_of(source)
        if path not in paths:
            raise ValidationError(
                "that directory does not belong to this project",
                detail={"path": path, "paths": list(paths)},
            )
        if len(paths) < 2:
            # Nothing to ungroup *from* — the honest fix is a rename.
            raise ValidationError(
                "this project has only one directory, so it is already on its own",
                detail={"path": path},
            )

        key, name = qualified_identity(path, taken_keys)
        return SplitPlan(
            source=source.id,
            path=path,
            remaining_paths=tuple(p for p in paths if p != path),
            remaining_pinned=tuple(p for p in self.pinned_of(source) if p != path),
            key=key,
            name=name,
        )


def qualified_identity(path: str, taken_keys: Iterable[str]) -> tuple[str, str]:
    """A free `(key, name)` for a directory being given its own project.

    The obvious key — the directory's own name — is exactly the one already
    taken, because sharing it is why the path was grouped in the first place.
    So walk up the path for the shortest qualification that is free:

        /mnt/backup/checkouts/agentic/graphrag
            graphrag                  (taken)
            agentic/graphrag          ← free, and it reads like a place
            checkouts/agentic/graphrag

    Falling back to a counter only when even the full path collides, which
    takes two directories that differ solely past 60 characters of slug.
    """
    taken = set(taken_keys)
    segments = [s for s in (path or "").strip().rstrip("/").split("/") if s]
    if not segments:
        segments = [UNKNOWN]

    for start in range(len(segments) - 1, -1, -1):
        tail = segments[start:]
        candidate = project_key("-".join(tail))
        if candidate not in taken:
            return candidate, "/".join(tail)

    base, name = project_key(segments[-1]), segments[-1]
    suffix = 2
    while f"{base}-{suffix}" in taken:
        suffix += 1
    return f"{base}-{suffix}", f"{name} ({suffix})"


def resolve_key(path: str, name: str, pinned: dict[str, str]) -> str:
    """Which project a directory belongs to: the pin if there is one, else the
    name. One function so the ingester and the tests cannot disagree."""
    return pinned.get(path) or project_key(name)


def _sorted_union(existing: Sequence[str], added: Sequence[str]) -> tuple[str, ...]:
    return tuple(sorted(set(existing) | set(added)))
