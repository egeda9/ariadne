"""Claude reads a session and emits the durable knowledge in it.

The one place an LLM writes into the graph. It emits the *same* document shape
`capture.py` accepts by hand, so automated and manual capture share a loader —
and the structured-output models below are that contract, in code.

Requires the Anthropic SDK and a key; imported lazily so nothing else has to.
"""
from __future__ import annotations

import os
from typing import Any, Callable, Iterator, Mapping

from pydantic import BaseModel

from ..domain.errors import DependencyUnavailableError
from ..domain.graph import LoadStats
from ..domain.organizations import OrgScope
from .config import Settings
from .neo4j_store.connection import Neo4jConnection

MAX_TRANSCRIPT_CHARS = 60_000  # bound the cost per session; head+tail if longer

SYSTEM = (
    "You distill durable engineering knowledge from a Claude Code session transcript. "
    "Keep ONLY what a developer would want to find later: bugs fixed (problem, root "
    "cause, the actual fix, files), decisions worth remembering (with rationale and "
    "alternatives), and reusable how-tos. DISCARD chatter, tool noise, exploration that "
    "went nowhere, and anything not durable. Be concrete and faithful to the transcript "
    "— never invent a fix that isn't there. Return empty lists when a category is absent."
)


class Fix(BaseModel):
    problem: str
    root_cause: str
    fix: str
    status: str  # resolved | partial | designed | unresolved
    files: list[str]


class Decision(BaseModel):
    statement: str
    rationale: str
    alternatives: list[str]


class Procedure(BaseModel):
    task: str
    steps: list[str]
    gotchas: list[str]


class SessionKnowledge(BaseModel):
    summary: str
    fixes: list[Fix]
    decisions: list[Decision]
    procedures: list[Procedure]


class ClaudeKnowledgeExtractor:
    """Distils one organization's sessions. Scoped, like everything that reads
    tenant data.

    The scope matters more here than almost anywhere else: this class *reads*
    sessions and *writes* what it distils from them. Unscoped, it would send
    another tenant's transcripts to Claude and file the result under yours —
    and the cost of that is paid twice, once in money and once in a knowledge
    base you can no longer trust.
    """

    def __init__(
        self,
        connection: Neo4jConnection,
        settings: Settings,
        scope: OrgScope,
        model: str | None = None,
    ):
        self._db = connection
        self._settings = settings
        self._scope = scope
        # Quality first: this decides what enters your long-term memory, and a
        # wrong fix captured once is read back for months. Set EXTRACT_MODEL to
        # claude-haiku-4-5 for a cheap bulk backfill.
        self.model = model or os.getenv("EXTRACT_MODEL", "claude-opus-5")

    @staticmethod
    def available() -> bool:
        """Whether extraction can run at all — the SDK is installed and a key is
        set. Asked before offering the action, so the UI can explain the gap
        instead of failing at the end of a click."""
        if not os.getenv("ANTHROPIC_API_KEY"):
            return False
        try:
            import anthropic  # noqa: F401
        except ImportError:
            return False
        return True

    def _require_available(self) -> None:
        if not os.getenv("ANTHROPIC_API_KEY"):
            raise DependencyUnavailableError(
                "ANTHROPIC_API_KEY is not set — extraction is the one step that "
                "calls out to Claude. Add it to .env and restart the server.",
                detail={"setting": "ANTHROPIC_API_KEY"},
            )
        try:
            import anthropic  # noqa: F401
        except ImportError as exc:
            raise DependencyUnavailableError(
                "The anthropic SDK is not installed — pip install -r requirements.txt",
            ) from exc

    def sessions(self, session_id: str | None, limit: int | None) -> list[dict]:
        query = f"MATCH (s:Session) WHERE s.messageCount > 3 AND {self._scope.predicate('s')}"
        if session_id:
            query += " AND s.id = $sid"
        query += " RETURN s.id AS id, s.title AS title ORDER BY s.startedAt DESC"
        if limit:
            query += " LIMIT $limit"
        with self._db.session() as session:
            return [
                dict(r)
                for r in session.run(query, sid=session_id, limit=limit, **self._scope.params)
            ]

    def pending(self) -> int:
        """Sessions in this org nothing has been extracted from yet.

        Counted off the `FROM_SESSION` edge the loader writes, so a re-run costs
        only the sessions that would actually add something.
        """
        query = f"""
        MATCH (s:Session) WHERE s.messageCount > 3 AND {self._scope.predicate('s')}
          AND NOT (:Knowledge)-[:FROM_SESSION]->(s)
        RETURN count(s) AS n
        """
        with self._db.session() as session:
            record = session.run(query, **self._scope.params).single()
        return int(record["n"]) if record else 0

    def transcript(self, session_id: str) -> tuple[str, dict[str, str]]:
        org = self._scope.predicate("s")
        text_query = f"""
        MATCH (m:Message)-[:IN_SESSION]->(s:Session {{id: $sid}})
        WHERE m.text IS NOT NULL AND m.text <> '' AND {org}
        RETURN m.role AS role, m.text AS text, m.tools AS tools ORDER BY m.ts
        """
        # `m` is bound across both hops on purpose. Anonymising the second
        # pattern matched every file any message anywhere had touched, so a
        # session's file list was really the whole database's.
        files_query = f"""
        MATCH (m:Message)-[:IN_SESSION]->(s:Session {{id: $sid}})
        WHERE {org}
        MATCH (m)-[:TOUCHED]->(e:Entity {{kind: 'file'}})
        RETURN DISTINCT e.name AS n, e.canonicalId AS p
        """
        params = self._scope.params
        with self._db.session() as session:
            rows = list(session.run(text_query, sid=session_id, **params))
            files = {r["n"]: r["p"] for r in session.run(files_query, sid=session_id, **params)}
        lines = []
        for row in rows:
            tools = f" [tools: {', '.join(row['tools'])}]" if row.get("tools") else ""
            lines.append(f"{row['role'].upper()}{tools}: {row['text']}")
        text = "\n\n".join(lines)
        if len(text) > MAX_TRANSCRIPT_CHARS:  # keep the problem and the resolution
            head = int(MAX_TRANSCRIPT_CHARS * 0.6)
            text = text[:head] + "\n\n…[middle omitted]…\n\n" + text[-(MAX_TRANSCRIPT_CHARS - head):]
        return text, files

    @staticmethod
    def to_document(knowledge: SessionKnowledge, sid: str, files: Mapping[str, str]) -> dict:
        def paths(names: list[str]) -> list[str]:
            return [files.get(name, name) for name in names]

        tag = sid[:8]
        return {
            "source": f"session:{sid}",
            "fixes": [
                {"id": f"fix-{tag}-{i}", "problem": x.problem, "root_cause": x.root_cause,
                 "fix": x.fix, "status": x.status, "files": paths(x.files), "session_id": sid}
                for i, x in enumerate(knowledge.fixes)
            ],
            "decisions": [
                {"id": f"dec-{tag}-{i}", "statement": x.statement, "rationale": x.rationale,
                 "alternatives": x.alternatives, "session_id": sid}
                for i, x in enumerate(knowledge.decisions)
            ],
            "procedures": [
                {"id": f"proc-{tag}-{i}", "task": x.task, "steps": x.steps,
                 "gotchas": x.gotchas, "session_id": sid}
                for i, x in enumerate(knowledge.procedures)
            ],
        }

    def run(
        self,
        session_id: str | None,
        limit: int | None,
        load: Callable[[Mapping[str, Any]], LoadStats],
    ) -> Iterator[tuple[str, LoadStats]]:
        self._require_available()
        import anthropic

        client = anthropic.Anthropic()
        for session in self.sessions(session_id, limit):
            text, files = self.transcript(session["id"])
            if not text.strip():
                continue
            response = client.messages.parse(
                model=self.model,
                # thinking and the JSON share this budget — leave room for both
                max_tokens=16_000,
                thinking={"type": "adaptive"},
                system=SYSTEM,
                messages=[{"role": "user",
                           "content": f"Session: {session['title']}\n\nTRANSCRIPT:\n{text}"}],
                output_format=SessionKnowledge,
            )
            document = self.to_document(response.parsed_output, session["id"], files)
            yield session["title"] or session["id"], load(document)
