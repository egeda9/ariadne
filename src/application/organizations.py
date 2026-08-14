"""Managing organizations."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from ..domain.errors import ConflictError, NotFoundError, ValidationError
from ..domain.organizations import Organization, slugify, validate_id, validate_name
from ..domain.ports import OrganizationPort


@dataclass(frozen=True, slots=True)
class OrganizationDeleted:
    id: str
    name: str
    nodes_deleted: int


class OrganizationService:
    def __init__(self, repository: OrganizationPort):
        self._repository = repository

    def list(self) -> Sequence[Organization]:
        return self._repository.list()

    def get(self, org_id: str) -> Organization:
        org = self._repository.get(validate_id(org_id))
        if org is None:
            raise NotFoundError("organization not found", detail={"id": org_id})
        return org

    def require(self, org_id: str | None) -> Organization:
        """Resolve the active organization, or explain precisely what is wrong.

        The client disables every operation until this succeeds, so the message
        has to distinguish "you picked nothing" from "you picked something that
        no longer exists" — they need different fixes.
        """
        if not org_id:
            raise ValidationError(
                "no organization selected — pick one before loading or viewing data"
            )
        return self.get(org_id)

    def create(self, name: str, org_id: str | None = None) -> Organization:
        clean_name = validate_name(name)
        # An explicit id is honoured (the CLI allows it); otherwise derive one.
        identifier = validate_id(org_id) if org_id else slugify(clean_name)
        return self._repository.create(identifier, clean_name)

    def rename(self, org_id: str, name: str) -> Organization:
        """Only the display name changes — the id is what data is stamped with,
        so renaming must never orphan a graph."""
        return self._repository.rename(validate_id(org_id), validate_name(name))

    def delete(self, org_id: str, confirm_name: str | None = None) -> OrganizationDeleted:
        """Delete an organization and everything inside it.

        `confirm_name` must match when the org holds data: this is the one call
        that destroys a whole tenant, and an id typo should not be enough.
        """
        org = self.get(org_id)
        if not org.is_empty and confirm_name != org.name:
            raise ConflictError(
                f"'{org.name}' holds {org.sessions} session(s), {org.messages} message(s) "
                f"and {org.knowledge} knowledge item(s) — repeat the name to confirm",
                detail={"expected": org.name, "id": org.id},
            )
        deleted = self._repository.delete(org.id)
        return OrganizationDeleted(id=org.id, name=org.name, nodes_deleted=deleted)
