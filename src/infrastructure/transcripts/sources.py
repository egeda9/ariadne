"""Reading transcripts from more than one coding agent.

`TranscriptSourcePort` says nothing about files — a source returns parsed
sessions and messages, however it obtains them. That matters here: Claude Code
and Codex write JSONL, but an editor-based agent may keep its history in SQLite
or a proprietary store, and that has to be able to plug in without reshaping the
port.

`CompositeTranscriptSource` merges several sources into the one ingest the
maintenance service already knows how to run. Session ids are namespaced by
agent, because two tools can and will mint the same id.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Protocol, Sequence

from ...domain.errors import DomainError


class AgentTranscriptSource(Protocol):
    """One coding agent's history."""

    agent: str

    def describe(self) -> str:
        """Where this source reads from, for the operator."""

    def available(self) -> bool:
        """Is there anything to read? Sources for tools you don't use say no."""

    def read(self) -> tuple[Mapping[str, Any], Sequence[Any]]:
        """(sessions_by_id, messages)."""


@dataclass(frozen=True, slots=True)
class SourceReport:
    """What one source contributed, and what it could not read.

    `unparsed` exists because a transcript format can change under us. A source
    that silently returns nothing is indistinguishable from one that read an
    empty directory, and the difference is the whole diagnosis.
    """

    agent: str
    sessions: int = 0
    messages: int = 0
    files_read: int = 0
    unparsed_lines: int = 0
    error: str | None = None

    @property
    def healthy(self) -> bool:
        return self.error is None and (self.messages > 0 or self.files_read == 0)


class CompositeTranscriptSource:
    """Every configured agent, read as one."""

    def __init__(self, sources: Sequence[AgentTranscriptSource]):
        self._sources = list(sources)
        self.reports: list[SourceReport] = []

    @property
    def sources(self) -> Sequence[AgentTranscriptSource]:
        return tuple(self._sources)

    def describe(self) -> str:
        active = [s for s in self._sources if s.available()]
        if not active:
            return "no transcript sources found"
        return " · ".join(f"{s.agent} ({s.describe()})" for s in active)

    def read(self) -> tuple[dict[str, Any], list[Any]]:
        """Merge every available source.

        One source failing does not sink the ingest: its error is recorded and
        the others still load. Losing Codex history should not cost you Claude's.
        """
        sessions: dict[str, Any] = {}
        messages: list[Any] = []
        self.reports = []

        for source in self._sources:
            if not source.available():
                continue
            try:
                found, produced = source.read()
            except DomainError as exc:
                self.reports.append(SourceReport(agent=source.agent, error=exc.message))
                continue
            except Exception as exc:  # noqa: BLE001 - one bad source, not a failed run
                self.reports.append(SourceReport(agent=source.agent, error=str(exc)))
                continue

            # Namespace ids: two agents can mint the same session id, and merging
            # them would splice unrelated conversations into one thread.
            for session_id, session in found.items():
                sessions[_key(source.agent, session_id)] = session
            messages.extend(produced)

            self.reports.append(
                SourceReport(
                    agent=source.agent,
                    sessions=len(found),
                    messages=len(produced),
                    files_read=getattr(source, "files_read", 0),
                    unparsed_lines=getattr(source, "unparsed_lines", 0),
                )
            )

        return sessions, messages


def _key(agent: str, session_id: str) -> str:
    """Claude Code keeps its bare ids so existing graphs stay addressable."""
    return session_id if agent == "claude-code" else f"{agent}:{session_id}"
