"""Operational endpoints: health, and the destructive rebuild."""
from __future__ import annotations

from fastapi import APIRouter

from ..dependencies import Injected, Maintenance, Space
from ..mappers import stats_to_schema
from ..schemas import (
    CustomizationsSchema,
    EmbedRequest,
    EmbedResponse,
    EmbeddingStatusSchema,
    ExtractedSessionSchema,
    ExtractRequest,
    ExtractResponse,
    ExtractionStatusSchema,
    ImportRequest,
    ImportResponse,
    HealthSchema,
    LoadStatsSchema,
    ResetRequest,
    ResetResponse,
    SourceReportSchema,
    TranscriptSourceSchema,
)

router = APIRouter(prefix="/api", tags=["admin"])


@router.get("/health", response_model=HealthSchema, summary="Liveness of the stack")
def health(container: Injected) -> HealthSchema:
    """Reports each dependency separately so a red light points at one thing."""
    try:
        container.connection.verify()
        neo4j = "ok"
    except Exception as exc:  # noqa: BLE001 - health must never raise
        neo4j = f"unavailable: {exc}"
    ui = "built" if (container.settings.web_dist / "index.html").exists() else "not built"
    return HealthSchema(status="ok" if neo4j == "ok" else "degraded", neo4j=neo4j, ui=ui)


@router.get("/customizations", response_model=CustomizationsSchema,
            summary="Hand-made edits a reset would discard")
def customizations(service: Maintenance) -> CustomizationsSchema:
    """Lets the reset confirmation say what you are actually about to lose,
    rather than warning in the abstract."""
    counts = dict(service.customizations())
    return CustomizationsSchema(**counts, total=sum(counts.values()))


@router.get("/sources", response_model=list[TranscriptSourceSchema],
            summary="Coding agents this app can read history from")
def sources(container: Injected) -> list[TranscriptSourceSchema]:
    """Lists every known agent, including ones with no data and ones not yet
    supported — a source you cannot see looks like an oversight rather than a
    deliberate gap."""
    return [
        TranscriptSourceSchema(
            agent=source.agent,
            label=getattr(source, "label", source.agent),
            supported=getattr(source, "supported", True),
            available=source.available(),
            location=source.describe(),
            reason=getattr(source, "reason", None),
        )
        for source in container.transcript_sources
    ]


@router.post("/import", response_model=ImportResponse,
             summary="Load transcripts into this organization")
def import_transcripts(
    service: Maintenance, space: Space, payload: ImportRequest
) -> ImportResponse:
    """Adds to the graph; deletes nothing.

    Every write is a MERGE on a stable key, so re-running picks up new sessions
    and leaves everything else identical. This is the everyday action — Reset is
    for when you want the graph rebuilt from scratch.
    """
    provenance, reports = service.rebuild_provenance(
        transcripts=space.transcripts_for(payload.sources or None)
    )
    return ImportResponse(
        provenance=dict(provenance),
        sources=[
            SourceReportSchema(
                agent=r.agent, sessions=r.sessions, messages=r.messages,
                filesRead=r.files_read, unparsedLines=r.unparsed_lines, error=r.error,
            )
            for r in reports
        ],
    )


def _embedding_status(service: Maintenance) -> EmbeddingStatusSchema:
    status = service.embedding_status()
    return EmbeddingStatusSchema(
        embedded=status.embedded, pending=status.pending,
        running=status.running, searchable=status.searchable,
        knowledgeEmbedded=status.knowledge_embedded,
        knowledgePending=status.knowledge_pending,
    )


@router.get("/embed", response_model=EmbeddingStatusSchema,
            summary="How much of this organization is searchable")
def embedding_status(service: Maintenance) -> EmbeddingStatusSchema:
    """Cheap enough to poll while a run is in flight — two counts and a
    liveness check."""
    return _embedding_status(service)


@router.post("/embed", response_model=EmbedResponse,
             summary="Start the embedding backfill in the background")
def start_embedding(service: Maintenance, payload: EmbedRequest) -> EmbedResponse:
    """Returns immediately: a full history is hours of CPU, so this cannot be a
    request the browser waits on.

    Idempotent — asking twice while one is running is a no-op rather than a
    second job competing for the same cores. The work is resumable, so stopping
    it and starting it again later loses nothing.
    """
    result = service.start_embedding(payload.sessions)
    status = _embedding_status(service)
    return EmbedResponse(
        status=result, embedded=status.embedded, pending=status.pending,
        running=status.running, searchable=status.searchable,
        knowledgeEmbedded=status.knowledgeEmbedded,
        knowledgePending=status.knowledgePending,
    )


@router.get("/extract", response_model=ExtractionStatusSchema,
            summary="Whether knowledge extraction can run, and over how much")
def extraction_status(space: Space) -> ExtractionStatusSchema:
    """Lets the empty Knowledge view offer the action *and* price it.

    Answered without calling Claude — it only counts sessions and checks that a
    key exists, so opening the view costs nothing.
    """
    extractor = space.knowledge_extractor()
    available = extractor.available()
    return ExtractionStatusSchema(
        available=available,
        reason=None if available else (
            "ANTHROPIC_API_KEY is not set. Extraction is the only step that calls "
            "out to Claude; add the key to .env and restart the server."
        ),
        model=extractor.model,
        sessions=len(extractor.sessions(session_id=None, limit=None)),
        pending=extractor.pending(),
    )


@router.post("/extract", response_model=ExtractResponse,
             summary="Have Claude distil knowledge from this org's sessions")
def extract(space: Space, payload: ExtractRequest) -> ExtractResponse:
    """Costs money: one Claude call per session, so `limit` is honoured strictly.

    Runs inline like `/api/import` rather than in the background, because the
    caller needs to see what was written — knowledge lands in the graph and is
    read back for months, so a silent fire-and-forget is the wrong shape.
    """
    extractor = space.knowledge_extractor(payload.model)
    results: list[ExtractedSessionSchema] = []
    totals: dict[str, int] = {}
    for title, stats in extractor.run(
        session_id=payload.session,
        limit=payload.limit,
        load=space.knowledge_repository.load,
    ):
        counts = {k: v for k, v in stats.counts.items() if v}
        results.append(ExtractedSessionSchema(title=title, counts=counts))
        for kind, count in counts.items():
            totals[kind] = totals.get(kind, 0) + count
    return ExtractResponse(
        model=extractor.model,
        sessions=results,
        knowledge=LoadStatsSchema(counts=totals, total=sum(totals.values())),
    )


@router.post("/reset", response_model=ResetResponse,
             summary="DESTRUCTIVE: wipe and rebuild the graph")
def reset(service: Maintenance, space: Space, payload: ResetRequest) -> ResetResponse:
    """Requires `confirm: "RESET"`. Rebuilds provenance and knowledge inline and
    kicks off embeddings in the background.

    Every hand-made edit is lost — renamed sessions, re-categorized items and
    entity kinds all revert to what the transcripts and `examples/*.json` say.
    Call `GET /api/customizations` first to tell the user what that costs."""
    report = service.reset(
        payload.confirm, transcripts=space.transcripts_for(payload.sources or None)
    )
    return ResetResponse(
        provenance=dict(report.provenance),
        sources=[
            SourceReportSchema(
                agent=r.agent, sessions=r.sessions, messages=r.messages,
                filesRead=r.files_read, unparsedLines=r.unparsed_lines, error=r.error,
            )
            for r in report.sources
        ],
        knowledge=stats_to_schema(report.knowledge),
        embedding=report.embedding,
    )
