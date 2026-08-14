"""Metadata the client needs to render the graph the way the server means it."""
from __future__ import annotations

from fastapi import APIRouter

from ..dependencies import Injected
from ..mappers import registry_to_schema
from ..schemas import MetaSchema

router = APIRouter(prefix="/api/meta", tags=["meta"])


@router.get("/node-types", response_model=MetaSchema, summary="The node-type catalog")
def node_types(container: Injected) -> MetaSchema:
    """Colours, shapes, display names, and which types have a category at all.

    The React client renders entirely from this, so declaring a new node type on
    the server is enough for it to appear correctly in the UI.
    """
    return registry_to_schema(container.registry, container.category_resolver)
