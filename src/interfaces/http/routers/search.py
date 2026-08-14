"""Semantic search."""
from __future__ import annotations

from fastapi import APIRouter, Query

from ..dependencies import Search
from ..mappers import fragment_to_schema
from ..schemas import FragmentSchema, RecallHitSchema, RecallResponse

router = APIRouter(prefix="/api", tags=["search"])


@router.get("/search", response_model=FragmentSchema, summary="Semantic search over messages")
def search(
    service: Search,
    q: str = Query(..., min_length=1, description="natural-language query"),
    k: int = Query(12, ge=1, le=100),
) -> FragmentSchema:
    return fragment_to_schema(service.search(q, k))


@router.get("/recall", response_model=RecallResponse,
            summary="Search, flattened for a reader with a token budget")
def recall(
    service: Search,
    q: str = Query(..., min_length=1, description="natural-language question"),
    k: int = Query(8, ge=1, le=50),
) -> RecallResponse:
    """Same retrieval and ranking as `/api/search`, projected down.

    `/api/search` returns a graph fragment because the explorer draws one. That
    shape costs roughly 3,000 tokens at k=12, nearly all of it structure a
    reader does not need. This returns titles, scores and short quotes instead,
    for callers that pay per token — a coding agent asking "have I solved this
    before?" being the one that matters.
    """
    hits = service.recall(q, k)
    return RecallResponse(
        query=q,
        hits=[
            # Field by field rather than `vars()`: RecallHit uses slots, so it
            # has no __dict__, and an implicit mapping would also let a domain
            # rename silently change the wire format.
            RecallHitSchema(
                kind=hit.kind, title=hit.title, snippet=hit.snippet,
                score=hit.score, session=hit.session, when=hit.when, id=hit.id,
            )
            for hit in hits
        ],
    )
