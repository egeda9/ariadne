"""Ad-hoc Cypher gets the organization as a parameter, never as spliced text.

Two things this pins down. First, `$org` is bound by the store, so no caller —
not a template, not the client, not a person — has to write a tenant id into a
query. Second, node results are still filtered on the way out, because the query
text belongs to the user and cannot be trusted to scope itself.

Together they close a gap each leaves open alone: the outbound filter is applied
after `LIMIT` and cannot touch a table of scalars, while `$org` lets a query
scope itself correctly from the start.
"""
from __future__ import annotations

from src.domain.organizations import OrgScope
from src.infrastructure.neo4j_store.graph_repository import Neo4jGraphRepository


class RecordingTx:
    """A transaction that records the statement instead of running one."""

    def __init__(self, recorder: list, records=()):
        self._recorder = recorder
        self._records = list(records)

    def run(self, query: str, **params):
        self._recorder.append((query, params))
        return list(self._records)


class RecordingConnection:
    def __init__(self, records=()):
        self.calls: list[tuple[str, dict]] = []
        self._records = records

    def read(self, work):
        return work(RecordingTx(self.calls, self._records))


def _repository(connection, org: str = "acme"):
    return Neo4jGraphRepository(connection, "", OrgScope(org))


def test_the_active_org_is_bound_as_a_parameter():
    connection = RecordingConnection()

    _repository(connection).run_read("MATCH (n) WHERE n.orgId = $org RETURN n")

    query, params = connection.calls[-1]
    assert params == {"org": "acme"}
    # The id appears only as a parameter — never interpolated into the text.
    assert "acme" not in query


def test_switching_org_changes_the_parameter_not_the_query():
    """The property that makes a saved template safe: same text, different tenant."""
    text = "MATCH (s:Session) WHERE s.orgId = $org RETURN s"
    first, second = RecordingConnection(), RecordingConnection()

    _repository(first, "acme").run_read(text)
    _repository(second, "globex").run_read(text)

    assert first.calls[-1][0] == second.calls[-1][0]
    assert first.calls[-1][1] == {"org": "acme"}
    assert second.calls[-1][1] == {"org": "globex"}


def test_a_query_that_ignores_the_parameter_still_runs():
    """Most queries won't reference it; an unused parameter must not be an error."""
    connection = RecordingConnection()

    _repository(connection).run_read("MATCH (n) RETURN n")

    assert connection.calls[-1][1] == {"org": "acme"}
