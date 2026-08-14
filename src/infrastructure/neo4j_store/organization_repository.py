"""Organizations in Neo4j (`OrganizationPort`).

`:Org` nodes are the one thing outside tenancy — they define it. Everything else
carries an `orgId` pointing back here.

Deleting an org deletes everything stamped with its id, batched so a large
tenant doesn't blow the heap in one transaction.
"""
from __future__ import annotations

from typing import Sequence

from ...domain.errors import ConflictError, NotFoundError
from ...domain.organizations import ORG_PROP, Organization
from .connection import Neo4jConnection
from .schema import ensure_schema


_LIST = f"""
MATCH (o:Org)
OPTIONAL MATCH (s:Session) WHERE s.{ORG_PROP} = o.id
WITH o, count(s) AS sessions
OPTIONAL MATCH (m:Message) WHERE m.{ORG_PROP} = o.id
WITH o, sessions, count(m) AS messages
OPTIONAL MATCH (k:Knowledge) WHERE k.{ORG_PROP} = o.id
RETURN o.id AS id, o.name AS name, toString(o.createdAt) AS created_at,
       sessions, messages, count(k) AS knowledge
ORDER BY toLower(o.name)
"""

_GET = """
MATCH (o:Org {id: $id})
RETURN o.id AS id, o.name AS name, toString(o.createdAt) AS created_at
"""

_CREATE = """
CREATE (o:Org {id: $id, name: $name, createdAt: datetime()})
RETURN o.id AS id, o.name AS name, toString(o.createdAt) AS created_at
"""

_RENAME = """
MATCH (o:Org {id: $id})
SET o.name = $name
RETURN o.id AS id, o.name AS name, toString(o.createdAt) AS created_at
"""

_COUNT_OWNED = f"MATCH (n) WHERE n.{ORG_PROP} = $id RETURN count(n) AS c"

_DELETE_OWNED = f"""
MATCH (n) WHERE n.{ORG_PROP} = $id
CALL (n) {{ DETACH DELETE n }} IN TRANSACTIONS OF 1000 ROWS
"""

_DELETE_ORG = "MATCH (o:Org {id: $id}) DETACH DELETE o"


def _organization(record) -> Organization:
    return Organization(
        id=record["id"],
        name=record["name"],
        created_at=record.get("created_at") if hasattr(record, "get") else record["created_at"],
        sessions=record["sessions"] if "sessions" in record.keys() else 0,
        messages=record["messages"] if "messages" in record.keys() else 0,
        knowledge=record["knowledge"] if "knowledge" in record.keys() else 0,
    )


class Neo4jOrganizationRepository:
    def __init__(self, connection: Neo4jConnection):
        self._db = connection

    def ensure_schema(self) -> None:
        ensure_schema(self._db)

    def list(self) -> Sequence[Organization]:
        self.ensure_schema()
        with self._db.session() as session:
            return [_organization(r) for r in session.run(_LIST)]

    def get(self, org_id: str) -> Organization | None:
        with self._db.session() as session:
            record = session.run(_GET, id=org_id).single()
        return _organization(record) if record else None

    def create(self, org_id: str, name: str) -> Organization:
        self.ensure_schema()
        if self.get(org_id) is not None:
            raise ConflictError(
                f"an organization with the id '{org_id}' already exists",
                detail={"id": org_id},
            )
        with self._db.session() as session:
            record = session.run(_CREATE, id=org_id, name=name).single()
        return _organization(record)

    def rename(self, org_id: str, name: str) -> Organization:
        with self._db.session() as session:
            record = session.run(_RENAME, id=org_id, name=name).single()
        if record is None:
            raise NotFoundError("organization not found", detail={"id": org_id})
        return _organization(record)

    def delete(self, org_id: str) -> int:
        with self._db.session() as session:
            owned = session.run(_COUNT_OWNED, id=org_id).single()["c"]
            session.run(_DELETE_OWNED, id=org_id)
            session.run(_DELETE_ORG, id=org_id)
        return owned
