"""FastAPI dependency providers.

Routers ask for a *service*, never for a driver or a settings object.

Every tenant-facing service is resolved through the active organization, which
comes from the `X-Org-Id` header. There is no unscoped path to those services —
`Workspace` is the only way to reach them, and it cannot be built without an org.
A request with no header, or an unknown one, fails before the router runs.
"""
from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Header, Request

from ...application.categorization import CategoryService
from ...application.cypher import CypherService
from ...application.exploration import ExplorationService
from ...application.knowledge import KnowledgeService
from ...application.maintenance import MaintenanceService
from ...application.organizations import OrganizationService
from ...application.projects import ProjectService
from ...application.renaming import RenameService
from ...application.search import SearchService
from ...container import Container
from ...domain.catalog import NodeTypeRegistry
from ...domain.organizations import Organization
from ...workspace import Workspace

ORG_HEADER = "X-Org-Id"


def get_container(request: Request) -> Container:
    return request.app.state.container


Injected = Annotated[Container, Depends(get_container)]


def get_organization_service(container: Injected) -> OrganizationService:
    return OrganizationService(container.organizations)


Organizations = Annotated[OrganizationService, Depends(get_organization_service)]


def get_active_org(
    service: Organizations,
    x_org_id: Annotated[str | None, Header(alias=ORG_HEADER)] = None,
) -> Organization:
    """Resolve the header into a real organization, or fail loudly.

    Deliberately not defaulted to "the only org" or "the first org": an
    ambiguous default is how data ends up in the wrong tenant.
    """
    return service.require(x_org_id)


ActiveOrg = Annotated[Organization, Depends(get_active_org)]


def get_workspace(container: Injected, org: ActiveOrg) -> Workspace:
    return container.workspace(org.id)


Space = Annotated[Workspace, Depends(get_workspace)]


def _scoped(name: str):
    """Pull one already-scoped service off the active workspace."""

    def provider(workspace: Space):
        return getattr(workspace, name)

    return provider


Exploration = Annotated[ExplorationService, Depends(_scoped("exploration"))]
Search = Annotated[SearchService, Depends(_scoped("search"))]
Categories = Annotated[CategoryService, Depends(_scoped("categories"))]
Knowledge = Annotated[KnowledgeService, Depends(_scoped("knowledge"))]
Cypher = Annotated[CypherService, Depends(_scoped("cypher"))]
Maintenance = Annotated[MaintenanceService, Depends(_scoped("maintenance"))]
Rename = Annotated[RenameService, Depends(_scoped("rename"))]
Projects = Annotated[ProjectService, Depends(_scoped("projects"))]


def get_registry(container: Injected) -> NodeTypeRegistry:
    return container.registry


Registry = Annotated[NodeTypeRegistry, Depends(get_registry)]
