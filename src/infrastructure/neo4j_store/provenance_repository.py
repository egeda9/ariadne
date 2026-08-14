"""The verbatim layer: Project / Session / Message / file Entity.

Implements `ProvenanceWritePort`. Idempotent by construction — every write is a
MERGE on a stable key (`Project.key`, `Session.id`, `Message.uuid`,
`Entity.canonicalId`), so re-running leaves the graph identical.
"""
from __future__ import annotations

from typing import Any, Iterator, Mapping, Sequence

from ...domain.organizations import ORG_PROP, OrgScope
from ...domain.projects import project_name, resolve_key
from .connection import Neo4jConnection
from .project_repository import Neo4jProjectRepository
from .schema import ensure_schema


# A project is keyed on its name, not its directory, so the same project worked
# on from two paths is one node holding both (see domain/projects.py). The
# UNWIND/collect dance is how you union-and-sort a list property without APOC:
# already-known paths are filtered out, the rest appended, the whole thing
# re-sorted so the list reads the same on every ingest.
_LOAD_PROJECTS = """
UNWIND $rows AS row
MERGE (p:Project {key: row.key, orgId: $org})
  ON CREATE SET p.name = row.name
WITH p, coalesce(p.paths, []) +
     [path IN row.paths WHERE NOT path IN coalesce(p.paths, [])] AS merged
UNWIND merged AS path
WITH p, path ORDER BY path
WITH p, collect(DISTINCT path) AS paths
SET p.paths = paths
"""

_LOAD_SESSIONS = """
UNWIND $rows AS s
MERGE (p:Project {key: s.project_key, orgId: $org})
  ON CREATE SET p.name = s.project_name, p.paths = [s.project_path]
MERGE (sess:Session {id: s.id, orgId: $org})
  SET sess.title = s.title,
      sess.gitBranch = s.branch,
      sess.cwd = s.cwd,
      sess.version = s.version,
      sess.messageCount = s.message_count,
      sess.startedAt = CASE WHEN s.started_at IS NULL THEN null ELSE datetime(s.started_at) END,
      sess.endedAt   = CASE WHEN s.ended_at   IS NULL THEN null ELSE datetime(s.ended_at)   END
MERGE (sess)-[:IN_PROJECT]->(p)
"""

_LOAD_MESSAGES = """
UNWIND $rows AS m
MATCH (sess:Session {id: m.session_id, orgId: $org})
MERGE (msg:Message {uuid: m.uuid, orgId: $org})
  SET msg.role = m.role,
      msg.text = m.text,
      msg.isSidechain = m.is_sidechain,
      msg.tools = m.tool_names,
      msg.ts = CASE WHEN m.ts IS NULL THEN null ELSE datetime(m.ts) END
MERGE (msg)-[:IN_SESSION]->(sess)
"""

_LOAD_REPLIES = """
UNWIND $rows AS e
MATCH (c:Message {uuid: e.child, orgId: $org})
MATCH (p:Message {uuid: e.parent, orgId: $org})
MERGE (c)-[:REPLY_TO]->(p)
"""

_LOAD_TOUCHES = """
UNWIND $rows AS t
MATCH (msg:Message {uuid: t.uuid, orgId: $org})
MERGE (e:Entity {canonicalId: t.file, orgId: $org})
  ON CREATE SET e.name = t.name, e.kind = 'file'
MERGE (msg)-[:TOUCHED]->(e)
"""

_LINK_NEXT = """
MATCH (p:Project)<-[:IN_PROJECT]-(s:Session)
WHERE s.startedAt IS NOT NULL AND s.orgId = $org AND p.orgId = $org
WITH p, s ORDER BY s.startedAt
WITH p, collect(s) AS sessions
UNWIND range(0, size(sessions) - 2) AS i
WITH sessions[i] AS a, sessions[i + 1] AS b
MERGE (a)-[:NEXT]->(b)
"""

BATCH = 1000


def _chunks(rows: Sequence[Any], size: int = BATCH) -> Iterator[Sequence[Any]]:
    for start in range(0, len(rows), size):
        yield rows[start : start + size]


class Neo4jProvenanceRepository:
    """Writes the verbatim layer, stamped with the target organization.

    The MERGE keys include `orgId`, so the same transcript ingested into two
    organizations produces two independent graphs rather than one shared node
    that both would then fight over.
    """

    def __init__(self, connection: Neo4jConnection, scope: OrgScope):
        self._db = connection
        self._scope = scope

    def setup(self) -> None:
        ensure_schema(self._db)

    def load(self, sessions: Mapping[str, Any], messages: Sequence[Any]) -> Mapping[str, int]:
        # Hand-made grouping wins over the name rule, and is read before any of
        # it is applied — otherwise every ingest would undo the last regrouping.
        pinned = dict(Neo4jProjectRepository(self._db, self._scope).pinned_paths())

        session_rows = []
        for s in sessions.values():
            if s.message_count <= 0:
                continue  # metadata-only ids (no message ever seen) aren't sessions
            path = s.project_path or "unknown"
            name = s.project_name or project_name(path)
            session_rows.append({
                "id": s.id, "title": s.title, "branch": s.branch, "cwd": s.cwd,
                "version": s.version, "message_count": s.message_count,
                "started_at": s.started_at, "ended_at": s.ended_at,
                "project_path": path,
                "project_name": name,
                "project_key": resolve_key(path, name, pinned),
            })

        # One row per project, carrying every path it was worked in, so the list
        # property is written once per ingest instead of once per session.
        projects: dict[str, dict[str, Any]] = {}
        for row in session_rows:
            project = projects.setdefault(
                row["project_key"],
                {"key": row["project_key"], "name": row["project_name"], "paths": []},
            )
            if row["project_path"] not in project["paths"]:
                project["paths"].append(row["project_path"])
        project_rows = [
            {**p, "paths": sorted(p["paths"])} for p in projects.values()
        ]
        message_rows = [
            {
                "uuid": m.uuid, "session_id": m.session_id, "role": m.role, "text": m.text,
                "is_sidechain": m.is_sidechain, "tool_names": m.tool_names, "ts": m.ts,
            }
            for m in messages
        ]
        known = {m.uuid for m in messages}
        reply_rows = [
            {"child": m.uuid, "parent": m.parent_uuid}
            for m in messages if m.parent_uuid and m.parent_uuid in known
        ]
        touch_rows = [
            {"uuid": m.uuid, "file": path, "name": path.rsplit("/", 1)[-1]}
            for m in messages for path in m.files
        ]

        with self._db.session() as session:
            for query, rows in (
                (_LOAD_PROJECTS, project_rows),
                (_LOAD_SESSIONS, session_rows),
                (_LOAD_MESSAGES, message_rows),
                (_LOAD_REPLIES, reply_rows),
                (_LOAD_TOUCHES, touch_rows),
            ):
                for batch in _chunks(rows):
                    session.run(query, rows=list(batch), **self._scope.params)
            session.run(_LINK_NEXT, **self._scope.params)

        return {
            "projects": len(project_rows),
            "sessions": len(session_rows),
            "messages": len(message_rows),
            "reply_edges": len(reply_rows),
            "file_touches": len(touch_rows),
        }
