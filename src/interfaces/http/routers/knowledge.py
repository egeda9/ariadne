"""Getting knowledge into the graph."""
from __future__ import annotations

from fastapi import APIRouter

from ..dependencies import Knowledge
from ..mappers import stats_to_schema
from ..schemas import (
    MarkdownUploadRequest,
    MarkdownUploadResponse,
    RecordRequest,
    RecordResponse,
    ReloadResponse,
)

router = APIRouter(prefix="/api", tags=["knowledge"])


@router.post("/load-md", response_model=MarkdownUploadResponse,
             summary="Ingest a Markdown file as a Note")
def load_markdown(service: Knowledge, payload: MarkdownUploadRequest) -> MarkdownUploadResponse:
    result = service.ingest_markdown(payload.filename, payload.content)
    return MarkdownUploadResponse(
        id=result.id, title=result.title, counts=dict(result.stats.counts)
    )


@router.post("/reload-knowledge", response_model=ReloadResponse,
             summary="Re-apply this organization's curated documents")
def reload_knowledge(service: Knowledge) -> ReloadResponse:
    """Idempotent: re-MERGEs every `examples/<org id>/*.json`. Does not touch
    provenance or embeddings.

    Reports the folder it read. The set is per-organization, so "loaded nothing"
    is only actionable if you can see which directory was empty.
    """
    result = service.reload_curated()
    stats = stats_to_schema(result.stats)
    return ReloadResponse(
        counts=stats.counts, total=stats.total,
        location=result.location, files=result.files,
    )


@router.post("/knowledge", response_model=RecordResponse,
             summary="Record one observation into the knowledge layer")
def record(service: Knowledge, payload: RecordRequest) -> RecordResponse:
    """The write half of the loop.

    Until now knowledge only arrived from a curated folder, a Markdown upload, or
    Claude reading a finished session — all after the fact. This lets whoever is
    doing the work record a conclusion as they reach it, which is what turns the
    graph from an archive into a memory that grows on its own.

    Adds only; ids are generated server-side, so a caller cannot overwrite an
    existing item by reusing one.
    """
    result = service.record(payload.kind, payload.model_dump(), payload.session)
    return RecordResponse(
        id=result.id, kind=result.kind, title=result.title,
        counts={k: v for k, v in result.stats.counts.items() if v},
        searchable=result.embedded,
    )
