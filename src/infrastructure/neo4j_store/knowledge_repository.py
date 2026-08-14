"""Upserting knowledge documents (`KnowledgeWritePort`).

The document schema — the same structured output the Claude extractor emits —
is described in `docs/knowledge-document.md`. Everything is MERGEd on a stable
key, so loading the same document twice leaves the graph identical.

The write is decomposed into small, named steps rather than one procedure, so
each MERGE reads as the fact it records.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

from ...domain.errors import ValidationError
from ...domain.graph import LoadStats
from ...domain.organizations import OrgScope
from .connection import Neo4jConnection
from .schema import ensure_schema


_UPSERT_ENTITIES = """
UNWIND $rows AS e
MERGE (n:Entity {canonicalId: e.cid, orgId: $org})
  ON CREATE SET n.name = e.name
SET n.kind = coalesce(e.kind, n.kind),
    n.aliases = e.aliases,
    n.note = coalesce(e.note, n.note)
"""

# apoc.merge.relationship gives us a dynamic relationship type — the whole point
# of typed facts is that the verb is data, not a hard-coded label.
_UPSERT_FACT = """
MATCH (a:Entity {canonicalId: $subj, orgId: $org})
MATCH (b:Entity {canonicalId: $obj, orgId: $org})
CALL apoc.merge.relationship(
  a, $relation, {},
  {status: $status, note: $note, source: $source}, b,
  {status: $status, note: $note, source: $source}
) YIELD rel
RETURN count(rel) AS c
"""

_UPSERT_QUERIES = """
UNWIND $rows AS q
MERGE (n:Query {id: q.id, orgId: $org})
SET n.name = q.name, n.dialect = q.dialect, n.project = q.project,
    n.sql = q.sql, n.note = q.note, n.source = q.source
"""

_UPSERT_FINDINGS = """
UNWIND $rows AS f
MERGE (n:Finding {id: f.id, orgId: $org})
SET n.statement = f.statement, n.verdict = f.verdict, n.status = f.status,
    n.observedAt = f.observed_at, n.note = f.note, n.source = f.source
"""

_LINK_TOUCHES = """
UNWIND $rows AS t
MATCH (q:Query {id: t.qid, orgId: $org})
MATCH (e:Entity {canonicalId: t.ecid, orgId: $org})
MERGE (q)-[:TOUCHES]->(e)
"""

_LINK_ABOUT = """
UNWIND $rows AS a
MATCH (f:Finding {id: a.fid, orgId: $org})
MATCH (e:Entity {canonicalId: a.ecid, orgId: $org})
MERGE (f)-[:ABOUT]->(e)
"""

_LINK_VERIFIED_BY = """
UNWIND $rows AS v
MATCH (f:Finding {id: v.fid, orgId: $org})
MATCH (q:Query {id: v.qid, orgId: $org})
MERGE (f)-[:VERIFIED_BY]->(q)
"""

_LINK_ENTITY_SESSION = """
UNWIND $rows AS e
MATCH (n:Entity {canonicalId: e.cid, orgId: $org})
MATCH (s:Session {id: $sid, orgId: $org})
MERGE (n)-[:MENTIONED_IN]->(s)
"""

# Fix / Decision / Procedure / Note all carry a shared :Knowledge label so the
# link queries below are written once instead of four times.
_UPSERT_KNOWLEDGE = {
    "fixes": """
        UNWIND $rows AS x
        MERGE (n:Fix {id: x.id, orgId: $org})
        SET n:Knowledge, n.problem = x.problem, n.rootCause = x.rootCause,
            n.fix = x.fix, n.status = x.status, n.source = x.source
    """,
    "decisions": """
        UNWIND $rows AS x
        MERGE (n:Decision {id: x.id, orgId: $org})
        SET n:Knowledge, n.statement = x.statement, n.rationale = x.rationale,
            n.alternatives = x.alternatives, n.source = x.source
    """,
    "procedures": """
        UNWIND $rows AS x
        MERGE (n:Procedure {id: x.id, orgId: $org})
        SET n:Knowledge, n.task = x.task, n.steps = x.steps,
            n.gotchas = x.gotchas, n.source = x.source
    """,
    "notes": """
        UNWIND $rows AS x
        MERGE (n:Note {id: x.id, orgId: $org})
        SET n:Knowledge, n.title = x.title, n.content = x.content,
            n.path = x.path, n.source = x.source
    """,
}

_LINK_KN_SESSION = """
UNWIND $rows AS r
MATCH (n:Knowledge {id: r.id, orgId: $org})
MATCH (s:Session {id: r.sid, orgId: $org})
MERGE (n)-[:FROM_SESSION]->(s)
"""

_LINK_KN_EVIDENCE = """
UNWIND $rows AS r
MATCH (n:Knowledge {id: r.id, orgId: $org})
MATCH (m:Message {uuid: r.uuid, orgId: $org})
MERGE (n)-[:EVIDENCE]->(m)
"""

_LINK_KN_FILES = """
UNWIND $rows AS r
MATCH (n:Knowledge {id: r.id, orgId: $org})
MERGE (e:Entity {canonicalId: r.path, orgId: $org})
  ON CREATE SET e.kind = 'file', e.name = r.name
MERGE (n)-[:TOUCHES]->(e)
"""


def canonical_id(name: str) -> str:
    return name.strip().lower()


@dataclass
class _Batch:
    """Rows accumulated from one document, ready to be written."""

    entities: list[dict] = field(default_factory=list)
    facts: list[dict] = field(default_factory=list)
    queries: list[dict] = field(default_factory=list)
    touches: list[dict] = field(default_factory=list)
    findings: list[dict] = field(default_factory=list)
    about: list[dict] = field(default_factory=list)
    verified_by: list[dict] = field(default_factory=list)
    knowledge: dict[str, list[dict]] = field(
        default_factory=lambda: {k: [] for k in _UPSERT_KNOWLEDGE}
    )
    kn_sessions: list[dict] = field(default_factory=list)
    kn_evidence: list[dict] = field(default_factory=list)
    kn_files: list[dict] = field(default_factory=list)


class DocumentReader:
    """Turns a knowledge document into write-ready rows (no I/O).

    Splitting parse from write means alias resolution and id validation are
    testable without a database, and a malformed document fails before anything
    has been written.
    """

    def read(self, document: Mapping[str, Any]) -> _Batch:
        source = document.get("source", "manual")
        batch = _Batch()
        aliases: dict[str, str] = {}

        for entity in document.get("entities", []) or []:
            cid = canonical_id(entity["name"])
            batch.entities.append({
                "cid": cid, "name": entity["name"], "kind": entity.get("kind"),
                "aliases": entity.get("aliases", []), "note": entity.get("note"),
            })
            aliases[cid] = cid
            for alias in entity.get("aliases", []) or []:
                aliases[canonical_id(alias)] = cid

        def resolve(name: str, context: str) -> str:
            cid = aliases.get(canonical_id(name))
            if not cid:
                raise ValidationError(f"{context} references undeclared entity '{name}'")
            return cid

        for fact in document.get("facts", []) or []:
            batch.facts.append({
                "subj": resolve(fact["subject"], "fact"),
                "obj": resolve(fact["object"], "fact"),
                "relation": fact["relation"].strip().upper().replace(" ", "_"),
                "status": fact.get("status", "confirmed"),
                "note": fact.get("note"), "source": source,
            })

        for query in document.get("queries", []) or []:
            batch.queries.append({
                "id": query["id"], "name": query.get("name"),
                "dialect": query.get("dialect"), "project": query.get("project"),
                "sql": query.get("sql"), "note": query.get("note"), "source": source,
            })
            for touched in query.get("touches", []) or []:
                batch.touches.append({
                    "qid": query["id"],
                    "ecid": resolve(touched, f"query {query['id']}.touches"),
                })

        for finding in document.get("findings", []) or []:
            batch.findings.append({
                "id": finding["id"], "statement": finding["statement"],
                "verdict": finding.get("verdict"),
                "status": finding.get("status", "confirmed"),
                "observed_at": finding.get("observed_at"),
                "note": finding.get("note"), "source": source,
            })
            for about in finding.get("about", []) or []:
                batch.about.append({
                    "fid": finding["id"],
                    "ecid": resolve(about, f"finding {finding['id']}.about"),
                })
            if finding.get("verified_by"):
                batch.verified_by.append(
                    {"fid": finding["id"], "qid": finding["verified_by"]}
                )

        shapes = {
            "fixes": lambda x: {
                "problem": x.get("problem"), "rootCause": x.get("root_cause"),
                "fix": x.get("fix"), "status": x.get("status", "resolved"),
            },
            "decisions": lambda x: {
                "statement": x.get("statement"), "rationale": x.get("rationale"),
                "alternatives": x.get("alternatives", []),
            },
            "procedures": lambda x: {
                "task": x.get("task"), "steps": x.get("steps", []),
                "gotchas": x.get("gotchas", []),
            },
            "notes": lambda x: {
                "title": x.get("title"), "content": x.get("content"), "path": x.get("path"),
            },
        }
        for kind, to_props in shapes.items():
            for item in document.get(kind, []) or []:
                node_id = item["id"]
                batch.knowledge[kind].append(
                    {"id": node_id, "source": source, **to_props(item)}
                )
                if item.get("session_id"):
                    batch.kn_sessions.append({"id": node_id, "sid": item["session_id"]})
                for uuid in item.get("evidence", []) or []:
                    batch.kn_evidence.append({"id": node_id, "uuid": uuid})
                for path in item.get("files", []) or []:
                    batch.kn_files.append(
                        {"id": node_id, "path": path, "name": path.rsplit("/", 1)[-1]}
                    )

        return batch


class Neo4jKnowledgeRepository:
    def __init__(self, connection: Neo4jConnection, scope: OrgScope,
                 reader: DocumentReader | None = None):
        self._db = connection
        self._scope = scope
        self._reader = reader or DocumentReader()

    def ensure_constraints(self) -> None:
        ensure_schema(self._db)

    def load(self, document: Mapping[str, Any]) -> LoadStats:
        batch = self._reader.read(document)  # validate before touching the graph
        session_id = document.get("session_id")

        ensure_schema(self._db)
        with self._db.session() as session:
            org = self._scope.params
            _run_if(session, _UPSERT_ENTITIES, batch.entities, org)
            for fact in batch.facts:  # dynamic type -> one call per fact
                session.run(_UPSERT_FACT, **fact, **org)
            _run_if(session, _UPSERT_QUERIES, batch.queries, org)
            _run_if(session, _LINK_TOUCHES, batch.touches, org)
            _run_if(session, _UPSERT_FINDINGS, batch.findings, org)
            _run_if(session, _LINK_ABOUT, batch.about, org)
            _run_if(session, _LINK_VERIFIED_BY, batch.verified_by, org)
            if session_id and batch.entities:
                session.run(_LINK_ENTITY_SESSION, rows=batch.entities,
                            sid=session_id, **org)

            for kind, query in _UPSERT_KNOWLEDGE.items():
                _run_if(session, query, batch.knowledge[kind], org)
            _run_if(session, _LINK_KN_SESSION, batch.kn_sessions, org)
            _run_if(session, _LINK_KN_EVIDENCE, batch.kn_evidence, org)
            _run_if(session, _LINK_KN_FILES, batch.kn_files, org)

        return LoadStats({
            "entities": len(batch.entities),
            "facts": len(batch.facts),
            "queries": len(batch.queries),
            "findings": len(batch.findings),
            **{kind: len(rows) for kind, rows in batch.knowledge.items()},
        })


def _run_if(session, query: str, rows: Sequence[Mapping[str, Any]],
            org: Mapping[str, str]) -> None:
    if rows:
        session.run(query, rows=list(rows), **org)
