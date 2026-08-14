"""The database schema, in one place.

Constraints used to be declared by whichever repository wrote those nodes. That
worked until tenancy: `entity_cid` is created by the provenance loader but
*enforced* against the knowledge loader too, so a repository that dropped only
"its own" legacy constraints left a live one blocking someone else's write.

Schema is a property of the database, not of a repository. One module owns it,
every entry point calls `ensure_schema`, and it is idempotent.
"""
from __future__ import annotations

from ...domain.organizations import ORG_PROP
from .connection import Neo4jConnection
from .migrations import migrate

#: Constraints from earlier shapes of the schema, dropped on sight.
#: The single-property ones predate organizations — each would now forbid a
#: second org from holding the same natural id. `project_path_org` predates
#: name-keyed projects: a project spanning two directories has no single path.
LEGACY_CONSTRAINTS = (
    "project_path", "session_id", "message_uuid", "entity_cid",
    "query_id", "finding_id", "fix_id", "decision_id", "procedure_id", "note_id",
    "project_path_org",
)

#: (name, label, natural key). Uniqueness is per organization.
UNIQUE_KEYS = (
    ("project_key_org", "Project", "key"),
    ("session_id_org", "Session", "id"),
    ("message_uuid_org", "Message", "uuid"),
    ("entity_cid_org", "Entity", "canonicalId"),
    ("query_id_org", "Query", "id"),
    ("finding_id_org", "Finding", "id"),
    ("fix_id_org", "Fix", "id"),
    ("decision_id_org", "Decision", "id"),
    ("procedure_id_org", "Procedure", "id"),
    ("note_id_org", "Note", "id"),
)

#: Every tenant-scoped read filters on this; without an index they table-scan.
INDEXED_LABELS = ("Session", "Message", "Project", "Entity", "Knowledge")

ORG_CONSTRAINT = "CREATE CONSTRAINT org_id IF NOT EXISTS FOR (o:Org) REQUIRE o.id IS UNIQUE"


def statements() -> list[str]:
    drops = [f"DROP CONSTRAINT {name} IF EXISTS" for name in LEGACY_CONSTRAINTS]
    uniques = [
        f"CREATE CONSTRAINT {name} IF NOT EXISTS "
        f"FOR (n:{label}) REQUIRE (n.{key}, n.{ORG_PROP}) IS UNIQUE"
        for name, label, key in UNIQUE_KEYS
    ]
    indexes = [
        f"CREATE INDEX {label.lower()}_org IF NOT EXISTS "
        f"FOR (n:{label}) ON (n.{ORG_PROP})"
        for label in INDEXED_LABELS
    ]
    return [ORG_CONSTRAINT, *drops, *uniques, *indexes]


def ensure_schema(connection: Neo4jConnection) -> None:
    """Idempotent. Safe to call on every entry point, and cheap after the first.

    Constraints first, then the data migrations: a migration may rely on a
    uniqueness rule the old shape did not have.
    """
    with connection.session() as session:
        for statement in statements():
            session.run(statement)
    migrate(connection)
