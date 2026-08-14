"""Shared fixtures.

The container is the seam: `Container(**overrides)` swaps every adapter for a
fake, and the services and routers above are the production ones, unmodified.
If a test needed to patch a service, the design would be wrong.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from src.container import Container
from src.domain.graph import GraphEdge, GraphNode
from src.infrastructure.config import Settings
from src.interfaces.http import create_app

from src.domain.organizations import Organization

from .fakes import (
    FakeDocumentSource,
    FakeEmbedder,
    FakeKnowledgeRepository,
    FakeOrganizations,
    FakeProjectGrouping,
    FakeProvenanceRepository,
    FakeTranscriptSource,
    FakeVectorIndex,
    InMemoryGraph,
    RecordingTaskLauncher,
)


@pytest.fixture
def nodes() -> list[GraphNode]:
    return [
        GraphNode(
            id="fix-1",
            labels=("Fix", "Knowledge"),
            props={
                "id": "fix-sftp",
                "problem": "SFTP connect could blow up the whole load",
                "rootCause": "no try/catch around connect",
                "fix": "wrap connect and return a graceful error",
                "status": "designed",
            },
        ),
        GraphNode(
            id="note-1",
            labels=("Note", "Knowledge"),
            props={"id": "note-runbook", "title": "Runbook", "content": "step one"},
        ),
        GraphNode(
            id="entity-1",
            labels=("Entity",),
            props={"canonicalId": "qc", "name": "QC", "kind": "system"},
        ),
        GraphNode(
            id="entity-file",
            labels=("Entity",),
            props={"canonicalId": "/tmp/a.cs", "name": "a.cs", "kind": "file"},
        ),
        GraphNode(
            id="finding-1",
            labels=("Finding",),
            props={"id": "f-1", "statement": "all 13 reached QC"},
        ),
        GraphNode(
            id="project-1", labels=("Project",),
            props={"key": "repo", "name": "repo", "paths": ["/repo", "/mnt/other/repo"]},
        ),
        GraphNode(
            id="project-2", labels=("Project",),
            props={"key": "billing", "name": "billing", "paths": ["/home/me/billing"]},
        ),
        GraphNode(
            id="session-1",
            labels=("Session",),
            props={"id": "sess-abc", "title": "Investigate the SFTP blowup",
                   "cwd": "/mnt/other/repo"},
        ),
        GraphNode(
            id="session-2",
            labels=("Session",),
            props={"id": "sess-def", "title": "Trace the billing import", "cwd": "/repo"},
        ),
    ]


@pytest.fixture
def edges() -> list[GraphEdge]:
    return [
        GraphEdge("fix-1", "entity-1", "TOUCHES"),
        GraphEdge("finding-1", "entity-1", "ABOUT", status="tentative"),
        GraphEdge("session-1", "project-1", "IN_PROJECT"),
        GraphEdge("session-2", "project-1", "IN_PROJECT"),
    ]


@pytest.fixture
def graph(nodes, edges) -> InMemoryGraph:
    return InMemoryGraph(nodes, edges)


@pytest.fixture
def parts(graph) -> dict:
    """Every fake adapter, keyed by the container's override names."""
    return {
        "graph": graph,
        "organizations": FakeOrganizations([
            Organization(id="acme", name="Acme", sessions=1, messages=2, knowledge=3),
            Organization(id="globex", name="Globex"),
        ]),
        "connection": object(),  # never touched: no adapter needs a driver here
        "knowledge_repository": FakeKnowledgeRepository(),
        "documents": FakeDocumentSource([("example.json", {"notes": [{"id": "n"}]})]),
        "provenance": FakeProvenanceRepository(),
        "project_grouping": FakeProjectGrouping(graph),
        "transcripts": FakeTranscriptSource(),
        "vector_index": FakeVectorIndex(),
        "knowledge_index": FakeVectorIndex(),
        "embedder": FakeEmbedder(),
        "tasks": RecordingTaskLauncher(),
    }


@pytest.fixture
def container(parts) -> Container:
    return Container(settings=Settings(), **parts)


ACTIVE_ORG = "acme"


@pytest.fixture
def client(container) -> TestClient:
    """Sends X-Org-Id by default — the header every scoped endpoint requires."""
    return TestClient(create_app(container), headers={"X-Org-Id": ACTIVE_ORG})


@pytest.fixture
def anonymous(container) -> TestClient:
    """No organization header: what the app looks like before you pick one."""
    return TestClient(create_app(container))
