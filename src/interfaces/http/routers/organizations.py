"""Organizations: the CRUD behind the header picker.

These are the only endpoints that are not org-scoped — they are what defines the
scopes. Everything else requires `X-Org-Id`.
"""
from __future__ import annotations

from fastapi import APIRouter

from ..dependencies import Organizations
from ..schemas import (
    OrganizationDeletedSchema,
    OrganizationSchema,
    RenameOrganizationRequest,
    CreateOrganizationRequest,
)

router = APIRouter(prefix="/api/orgs", tags=["organizations"])


def _to_schema(org) -> OrganizationSchema:
    return OrganizationSchema(
        id=org.id, name=org.name, createdAt=org.created_at,
        sessions=org.sessions, messages=org.messages, knowledge=org.knowledge,
    )


@router.get("", response_model=list[OrganizationSchema], summary="List organizations")
def list_organizations(service: Organizations) -> list[OrganizationSchema]:
    """With counts, so the picker can show what each one holds."""
    return [_to_schema(o) for o in service.list()]


@router.post("", response_model=OrganizationSchema, status_code=201,
             summary="Create an organization")
def create_organization(
    service: Organizations, payload: CreateOrganizationRequest
) -> OrganizationSchema:
    """The id is derived from the name unless one is given. It is permanent —
    every node is stamped with it."""
    return _to_schema(service.create(payload.name, payload.id))


@router.get("/{org_id}", response_model=OrganizationSchema, summary="One organization")
def get_organization(service: Organizations, org_id: str) -> OrganizationSchema:
    return _to_schema(service.get(org_id))


@router.post("/{org_id}/rename", response_model=OrganizationSchema,
             summary="Rename an organization")
def rename_organization(
    service: Organizations, org_id: str, payload: RenameOrganizationRequest
) -> OrganizationSchema:
    """Changes the display name only; the id stays, so no data is orphaned."""
    return _to_schema(service.rename(org_id, payload.name))


@router.delete("/{org_id}", response_model=OrganizationDeletedSchema,
               summary="DESTRUCTIVE: delete an organization and all its data")
def delete_organization(
    service: Organizations, org_id: str, confirm: str | None = None
) -> OrganizationDeletedSchema:
    """Requires `?confirm=<exact name>` when the organization holds anything."""
    result = service.delete(org_id, confirm)
    return OrganizationDeletedSchema(
        id=result.id, name=result.name, nodesDeleted=result.nodes_deleted
    )
