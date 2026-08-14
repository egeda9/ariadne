"""Giving a node a name of your own."""
from __future__ import annotations

from fastapi import APIRouter

from ..dependencies import Rename
from ..mappers import rename_to_schema
from ..schemas import RenameRequest, RenameResponse

router = APIRouter(prefix="/api", tags=["rename"])


@router.post("/rename", response_model=RenameResponse,
             summary="Rename a session or a project")
def rename(service: Rename, payload: RenameRequest) -> RenameResponse:
    """A session's title is derived from its transcript and a project's name from
    its directory; this overrides either.

    The override is stored separately from the derived title, so it survives a
    re-ingest — and for a project it never changes the key that groups it, so
    renaming cannot scatter its sessions. Sending an empty title clears the
    override and the derived name returns — which is how "reset to the original"
    is expressed.

    Which types accept a rename is declared in the catalog and reported by
    `/api/meta/node-types` as `renamable`; everything else is rejected.
    """
    return rename_to_schema(service.rename(payload.id, payload.title))
