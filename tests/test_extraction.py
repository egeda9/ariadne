"""Knowledge extraction: tenancy, and refusing to start what it can't finish.

Extraction is the one action that spends money and the one that both reads and
writes tenant data, so the two things worth pinning down are that it never
looks outside its organization, and that a missing key is reported before any
work begins rather than as a stack trace at the end.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from src.container import Container
from src.domain.errors import DependencyUnavailableError
from src.domain.organizations import OrgScope
from src.infrastructure.config import Settings
from src.infrastructure.extraction import ClaudeKnowledgeExtractor
from src.interfaces.http import create_app

from .conftest import ACTIVE_ORG
from .fakes import RecordingConnection


@pytest.fixture(autouse=True)
def no_api_key(monkeypatch):
    """The default posture for tests: no key, so nothing can call out."""
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)


@pytest.fixture
def connection() -> RecordingConnection:
    return RecordingConnection(rows=[{"id": "sess-1", "title": "A session", "n": 3}])


@pytest.fixture
def extractor(connection) -> ClaudeKnowledgeExtractor:
    return ClaudeKnowledgeExtractor(connection, Settings(), OrgScope("acme"))


def test_session_listing_is_scoped_to_the_org(extractor, connection):
    extractor.sessions(session_id=None, limit=5)

    query, params = connection.queries[-1]
    assert "orgId = $org" in query
    assert params["org"] == "acme"


def test_pending_count_is_scoped_to_the_org(extractor, connection):
    assert extractor.pending() == 3

    query, params = connection.queries[-1]
    assert "orgId = $org" in query
    assert params["org"] == "acme"


@pytest.fixture
def transcript_reader() -> tuple[ClaudeKnowledgeExtractor, RecordingConnection]:
    """Rows shaped for both statements `transcript()` issues — the message text
    and the file list."""
    connection = RecordingConnection(rows=[
        {"role": "user", "text": "why does it fail?", "tools": None,
         "n": "a.cs", "p": "/repo/a.cs"},
    ])
    return ClaudeKnowledgeExtractor(connection, Settings(), OrgScope("acme")), connection


def test_transcript_reads_only_this_orgs_messages(transcript_reader):
    extractor, connection = transcript_reader
    extractor.transcript("sess-1")

    assert connection.queries, "expected the transcript to be queried"
    for query, params in connection.queries:
        assert "orgId = $org" in query
        assert params["org"] == "acme"


def test_file_list_stays_within_the_session(transcript_reader):
    """The files query binds `m` across both hops. Anonymised, it returned every
    file any message anywhere had touched — the whole database's, not this
    session's."""
    extractor, connection = transcript_reader
    text, files = extractor.transcript("sess-1")

    files_query = next(q for q, _ in connection.queries if "TOUCHED" in q)
    assert "MATCH (m)-[:TOUCHED]->" in files_query
    assert files == {"a.cs": "/repo/a.cs"}
    assert "why does it fail?" in text


def test_run_refuses_without_a_key(extractor):
    with pytest.raises(DependencyUnavailableError) as raised:
        list(extractor.run(session_id=None, limit=1, load=lambda _doc: None))

    assert "ANTHROPIC_API_KEY" in raised.value.message


def test_availability_follows_the_key(extractor, monkeypatch):
    assert extractor.available() is False
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    assert extractor.available() is True


# ------------------------------------------------------------------ over HTTP
@pytest.fixture
def api(parts, connection) -> TestClient:
    """The real router and services; only the driver is a fake."""
    container = Container(settings=Settings(), **{**parts, "connection": connection})
    return TestClient(create_app(container), headers={"X-Org-Id": ACTIVE_ORG})


def test_status_explains_the_missing_key_without_calling_claude(api):
    body = api.get("/api/extract").json()

    assert body["available"] is False
    assert "ANTHROPIC_API_KEY" in body["reason"]
    # Still counts the work, so the view can say what is waiting.
    assert body["sessions"] == 1


def test_extract_reports_the_missing_key_as_unavailable(api):
    response = api.post("/api/extract", json={"limit": 1})

    assert response.status_code == 503
    assert response.json()["kind"] == "DependencyUnavailableError"


def test_extract_requires_an_organization(container, connection):
    """No header, no extraction — the same rule every scoped endpoint follows."""
    anonymous = TestClient(create_app(container))

    assert anonymous.post("/api/extract", json={"limit": 1}).status_code == 400
