"""Grouping projects by hand.

Projects group themselves by name at ingest, which is a good guess and no more.
These two routes are how a human overrules it, and the override is stored so the
next `python backfill.py` keeps it — see `src/domain/projects.py`.
"""
from __future__ import annotations

from fastapi import APIRouter

from ..dependencies import Projects
from ..mappers import node_to_schema
from ..schemas import (
    GroupProjectsRequest,
    GroupProjectsResponse,
    UngroupProjectRequest,
    UngroupProjectResponse,
)

router = APIRouter(prefix="/api/projects", tags=["projects"])


@router.post("/group", response_model=GroupProjectsResponse,
             summary="Group two projects into one")
def group(service: Projects, payload: GroupProjectsRequest) -> GroupProjectsResponse:
    """Fold `source` into `target`: every directory, and every session, moves.

    The moved directories are pinned to the target, so a later ingest routes
    them there instead of re-deriving the split this call just healed. `source`
    is deleted once its sessions have been relinked — never before.
    """
    result = service.group(payload.source, payload.target)
    return GroupProjectsResponse(
        project=node_to_schema(result.project),
        absorbed=result.absorbed,
        pathsMoved=result.paths_moved,
        sessionsMoved=result.sessions_moved,
    )


@router.post("/ungroup", response_model=UngroupProjectResponse,
             summary="Split one directory out into its own project")
def ungroup(service: Projects, payload: UngroupProjectRequest) -> UngroupProjectResponse:
    """Give one of a project's `paths` a project of its own.

    Used when two unrelated directories share a basename (`api`, `web`) and the
    automatic rule put them together. The new project gets a key qualified by
    its parent directory, and the path is pinned to it.
    """
    result = service.ungroup(payload.id, payload.path)
    return UngroupProjectResponse(
        project=node_to_schema(result.project),
        remaining=node_to_schema(result.remaining),
        path=result.path,
        sessionsMoved=result.sessions_moved,
    )
