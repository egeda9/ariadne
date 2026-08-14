"""Data migrations — bringing an existing graph to the current shape.

Constraints and indexes are declarative, so `schema.py` can just re-assert them.
Data is not: when the *meaning* of a node changes, someone has to rewrite the
nodes that were written under the old meaning. That is this module.

Each migration is idempotent and self-detecting — it finds its own work with a
query and does nothing when there is none, so `ensure_schema` can call it on
every entry point without a version table to keep honest.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any

from ...domain.organizations import ORG_PROP
from ...domain.projects import project_key, project_name
from .connection import Neo4jConnection

#: Projects written before identity moved from the path to the name.
_UNKEYED_PROJECTS = f"""
MATCH (p:Project) WHERE p.key IS NULL
OPTIONAL MATCH (p)<-[:IN_PROJECT]-(s:Session)
RETURN elementId(p) AS eid, p.path AS path, p.name AS name,
       p.{ORG_PROP} AS org, count(s) AS sessions
"""

#: Fold a group of same-named projects into one. The survivor takes the union of
#: the paths; the others hand over their sessions and go. `absorbed` is usually
#: empty (a project that simply gains a `key`), and an empty UNWIND drops the
#: row *after* the SET above it has run — which is exactly the wanted behaviour.
_FOLD_PROJECTS = """
UNWIND $groups AS g
MATCH (survivor:Project) WHERE elementId(survivor) = g.survivor
SET survivor.key = g.key, survivor.name = g.name, survivor.paths = g.paths
REMOVE survivor.path
WITH survivor, g
UNWIND g.absorbed AS absorbed_id
MATCH (other:Project) WHERE elementId(other) = absorbed_id
OPTIONAL MATCH (s:Session)-[r:IN_PROJECT]->(other)
DELETE r
WITH survivor, other, collect(s) AS sessions
FOREACH (s IN sessions | MERGE (s)-[:IN_PROJECT]->(survivor))
DETACH DELETE other
"""


def migrate(connection: Neo4jConnection) -> None:
    """Run every pending data migration. Idempotent."""
    key_projects_by_name(connection)


def key_projects_by_name(connection: Neo4jConnection) -> int:
    """Give path-keyed projects a name key, folding duplicates together.

    Returns the number of projects that were absorbed into another — 0 once the
    graph is already migrated, which is the steady state.
    """
    with connection.session() as session:
        rows = [dict(record) for record in session.run(_UNKEYED_PROJECTS)]
        if not rows:
            return 0

        groups = _plan(rows)
        session.run(_FOLD_PROJECTS, groups=groups)
        return sum(len(g["absorbed"]) for g in groups)


def _plan(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Group the old nodes by (org, key) and choose a survivor for each.

    The busiest node survives: it is the one whose element id is most likely to
    be sitting in somebody's open tab, and relinking few sessions beats
    relinking many.
    """
    buckets: dict[tuple[Any, str], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        name = row.get("name") or project_name(row.get("path"))
        buckets[(row.get("org"), project_key(name))].append({**row, "name": name})

    groups = []
    for (_org, key), members in buckets.items():
        members.sort(key=lambda m: (-m["sessions"], m["eid"]))
        survivor, absorbed = members[0], members[1:]
        paths = sorted({m["path"] for m in members if m.get("path")})
        groups.append({
            "survivor": survivor["eid"],
            "key": key,
            "name": survivor["name"],
            "paths": paths,
            "absorbed": [m["eid"] for m in absorbed],
        })
    return groups
