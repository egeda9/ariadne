"""Organizations — the tenancy boundary.

Neo4j Community serves a single database, so tenancy is a property on every
node rather than a database per tenant. That trade has one sharp edge: a query
that forgets its filter silently returns another organization's data. The
mitigations are structural, not disciplinary:

  * `OrgScope` is the only thing that renders the filter, and it renders a
    parameterised predicate — no string interpolation of ids;
  * repositories take a scope **at construction**, so an unscoped query is not
    something you can forget to write, it is something you cannot build;
  * the HTTP layer resolves the scope once per request and hands out a
    `Workspace` of already-scoped services.

Read `ARCHITECTURE.md` → Multi-tenancy for what is *not* covered (ad-hoc Cypher).
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from .errors import ValidationError

#: Every tenant-owned node carries this. One name, one place.
ORG_PROP = "orgId"

MAX_NAME_CHARS = 60
_SLUG_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,38}[a-z0-9]|[a-z0-9]")


@dataclass(frozen=True, slots=True)
class Organization:
    """A tenant. `id` is the slug: readable in URLs, CLI flags and headers."""

    id: str
    name: str
    created_at: str | None = None
    #: Populated by listings that count what the org holds.
    sessions: int = 0
    messages: int = 0
    knowledge: int = 0

    @property
    def is_empty(self) -> bool:
        return not (self.sessions or self.messages or self.knowledge)


def slugify(name: str) -> str:
    """A stable, readable id derived from the name.

    Deliberately conservative: an id travels in an `X-Org-Id` header and a
    `--org` flag, so it stays to characters that never need escaping.
    """
    normalised = unicodedata.normalize("NFKD", name or "")
    ascii_only = normalised.encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_only.lower()).strip("-")[:40].strip("-")
    if not slug:
        raise ValidationError(
            "a name must contain at least one letter or digit", detail={"name": name}
        )
    return slug


def validate_name(name: str) -> str:
    cleaned = " ".join((name or "").split())
    if not cleaned:
        raise ValidationError("an organization needs a name")
    if len(cleaned) > MAX_NAME_CHARS:
        raise ValidationError(f"a name may be at most {MAX_NAME_CHARS} characters")
    return cleaned


def validate_id(org_id: str) -> str:
    cleaned = (org_id or "").strip().lower()
    if not cleaned or not _SLUG_RE.fullmatch(cleaned):
        raise ValidationError(
            "an organization id must be 1-40 characters: lowercase letters, "
            "digits and dashes",
            detail={"id": org_id},
        )
    return cleaned


@dataclass(frozen=True, slots=True)
class OrgScope:
    """The tenancy filter, as Cypher.

    Always parameterised — the id reaches the database as `$org`, never spliced
    into the query text.
    """

    org_id: str

    PARAM = "org"

    def predicate(self, var: str = "n") -> str:
        return f"{var}.{ORG_PROP} = ${self.PARAM}"

    def pattern(self) -> str:
        """Inline form for a node pattern: `MATCH (n:Session {orgId: $org})`."""
        return f"{{{ORG_PROP}: ${self.PARAM}}}"

    @property
    def params(self) -> dict[str, str]:
        return {self.PARAM: self.org_id}

    def stamp(self, props: dict) -> dict:
        """Tag a property map so a written node belongs to this org."""
        return {**props, ORG_PROP: self.org_id}
