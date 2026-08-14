"""Reading and changing an item's category."""
from __future__ import annotations

from fastapi import APIRouter, Query

from ..dependencies import Categories, Registry
from ..mappers import category_change_to_schema, category_state_to_schema
from ..schemas import (
    CategoryChangeRequest,
    CategoryChangeResponse,
    CategoryStateSchema,
    CategoryVocabularySchema,
)

router = APIRouter(prefix="/api", tags=["categories"])


@router.get("/categories", response_model=CategoryVocabularySchema,
            summary="Category vocabularies")
def vocabulary(service: Categories, registry: Registry) -> CategoryVocabularySchema:
    """The fixed knowledge categories and the entity kinds already in use."""
    return CategoryVocabularySchema(
        knowledge=list(registry.categories),
        entityKinds=list(service.vocabulary().entity_kinds),
    )


@router.get("/category", response_model=CategoryStateSchema,
            summary="How this item may be categorized")
def state(service: Categories, id: str = Query(...)) -> CategoryStateSchema:
    """Drives the category control: current value, options, and whether it is
    editable at all — so the client never has to know the rules itself."""
    return category_state_to_schema(service.describe(id))


@router.post("/category", response_model=CategoryChangeResponse,
             summary="Change an item's category")
def change(service: Categories, payload: CategoryChangeRequest) -> CategoryChangeResponse:
    """Re-label a knowledge item (content is remapped onto the new shape) or set
    an entity's kind. Which of the two happens is decided by the item, not the
    caller."""
    return category_change_to_schema(service.change(payload.id, payload.category))
