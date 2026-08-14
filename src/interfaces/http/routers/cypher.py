"""Ad-hoc read-only Cypher."""
from __future__ import annotations

from fastapi import APIRouter

from ..dependencies import Cypher
from ..mappers import fragment_to_schema
from ..schemas import CypherRequest, FragmentSchema

router = APIRouter(prefix="/api", tags=["cypher"])


@router.post("/cypher", response_model=FragmentSchema, summary="Run a read-only query")
def run(service: Cypher, payload: CypherRequest) -> FragmentSchema:
    """Nodes and relationships render as a graph; scalar columns come back as
    `rows` for a table. Writes are refused twice over — see `ReadOnlyQuery`."""
    return fragment_to_schema(service.run(payload.query))
