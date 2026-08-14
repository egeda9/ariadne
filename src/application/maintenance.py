"""Rebuilding the graph: provenance backfill and the destructive full reset."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Sequence

from ..domain.errors import ValidationError
from ..domain.graph import LoadStats
from ..domain.ports import (
    GraphWritePort,
    ProvenanceWritePort,
    TaskLauncherPort,
    TranscriptSourcePort,
)
from .knowledge import KnowledgeService

Progress = Callable[[str], None]

RESET_CONFIRMATION = "RESET"


@dataclass(frozen=True, slots=True)
class EmbeddingStatus:
    """How much of this organization is searchable, and whether that is changing."""

    embedded: int = 0
    pending: int = 0
    running: bool = False
    #: The distilled layer is counted separately: it is tiny and fast, so
    #: "3 of 3 knowledge items" alongside "4,660 of 12,700 messages" tells you
    #: which half of search is actually ready.
    knowledge_embedded: int = 0
    knowledge_pending: int = 0

    @property
    def searchable(self) -> bool:
        return self.embedded > 0


@dataclass(frozen=True, slots=True)
class ResetReport:
    provenance: Mapping[str, int] = field(default_factory=dict)
    #: Per-source outcome, so "it imported nothing" names which source.
    sources: Sequence[Any] = ()
    knowledge: LoadStats = field(default_factory=LoadStats)
    embedding: str = "not started"


class MaintenanceService:
    """The two rebuild paths, shared by the HTTP admin route and the CLI.

    Both callers get the same behaviour and the same ordering guarantees; only
    the confirmation ritual differs, and that belongs to the caller.
    """

    def __init__(
        self,
        transcripts: TranscriptSourcePort,
        provenance: ProvenanceWritePort,
        knowledge: KnowledgeService,
        graph,  # GraphReadPort + GraphWritePort
        tasks: TaskLauncherPort,
        org_id: str = "",
        index=None,  # VectorIndexPort, for reporting embedding coverage
        knowledge_index=None,  # the distilled layer's index
    ):
        self._transcripts = transcripts
        self._provenance = provenance
        self._knowledge = knowledge
        self._graph = graph
        self._tasks = tasks
        self._org_id = org_id
        self._index = index
        self._knowledge_index = knowledge_index

    # ------------------------------------------------------------- embeddings
    def embedding_status(self) -> "EmbeddingStatus":
        """Coverage, and whether a run is already under way.

        Cheap enough to poll: two counts and a liveness check on a pid.
        """
        embedded = self._index.count_embedded() if self._index else 0
        pending = self._index.count_pending() if self._index else 0
        return EmbeddingStatus(
            embedded=embedded,
            pending=pending,
            running=self._tasks.running("embeddings", self._org_id),
            knowledge_embedded=self._knowledge_index.count_embedded() if self._knowledge_index else 0,
            knowledge_pending=self._knowledge_index.count_pending() if self._knowledge_index else 0,
        )

    def start_embedding(self, sessions: int | None = None) -> str:
        """Kick off the backfill out of band. Idempotent: a second call while
        one is running is a no-op, not a second job competing for the cores."""
        args = ["--sessions", str(sessions)] if sessions else []
        return self._tasks.launch("embeddings", self._org_id, args)

    def customizations(self) -> Mapping[str, int]:
        """Hand-made edits a rebuild would discard, so callers can warn first."""
        return self._graph.customizations()

    def rebuild_provenance(
        self, progress: Progress | None = None, transcripts=None
    ) -> tuple[Mapping[str, int], Sequence[Any]]:
        """Ingest from the given reader, or every available source."""
        say = progress or (lambda _m: None)
        source = transcripts or self._transcripts
        say(f"parsing transcripts from {source.describe()}")
        sessions, messages = source.read()
        self._provenance.setup()
        stats = self._provenance.load(sessions, messages)
        say(f"loaded {stats.get('sessions', 0)} sessions, {stats.get('messages', 0)} messages")

        reports = getattr(source, "reports", [])
        for report in reports:
            if report.error:
                say(f"  {report.agent}: FAILED — {report.error}")
            else:
                note = (
                    f", {report.unparsed_lines} unreadable line(s)"
                    if report.unparsed_lines else ""
                )
                say(f"  {report.agent}: {report.sessions} sessions, "
                    f"{report.messages} messages from {report.files_read} file(s){note}")
        return stats, reports

    def reload_knowledge(self, progress: Progress | None = None) -> LoadStats:
        say = progress or (lambda _m: None)
        result = self._knowledge.reload_curated()
        say(f"curated documents reloaded from {result.location}")
        return result.stats

    def reset(
        self,
        confirmation: str,
        *,
        rebuild_provenance: bool = True,
        embed: bool = True,
        progress: Progress | None = None,
        transcripts=None,
    ) -> ResetReport:
        """DESTRUCTIVE. Wipe, then rebuild provenance and knowledge.

        The confirmation token is checked here rather than at the edge so every
        delivery mechanism is equally guarded.
        """
        if confirmation != RESET_CONFIRMATION:
            raise ValidationError(f"confirmation required — expected '{RESET_CONFIRMATION}'")

        say = progress or (lambda _m: None)
        say("wiping graph")
        self._graph.wipe()

        provenance: Mapping[str, int] = {}
        reports: Sequence[Any] = ()
        if rebuild_provenance:
            provenance, reports = self.rebuild_provenance(progress, transcripts)

        knowledge = self.reload_knowledge(progress)
        # Named organization: without it the job used to die on startup while
        # this call still reported "rebuilding in background".
        embedding = self._tasks.launch("embeddings", self._org_id) if embed else "skipped"
        return ResetReport(
            provenance=provenance, sources=reports,
            knowledge=knowledge, embedding=embedding,
        )
