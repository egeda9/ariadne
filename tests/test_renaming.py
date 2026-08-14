"""Renaming — sessions and projects, durable across a re-ingest."""
from __future__ import annotations

import pytest

from src.domain.catalog import CATALOG
from src.domain.categories import SetProperty
from src.domain.errors import ValidationError
from src.domain.graph import GraphNode
from src.domain.renaming import RenamePolicy

policy = RenamePolicy(CATALOG)


def session(**props) -> GraphNode:
    return GraphNode(id="s1", labels=("Session",), props={"title": "derived title", **props})


def project(**props) -> GraphNode:
    return GraphNode(
        id="p1", labels=("Project",),
        props={"key": "graphrag", "name": "graphrag", "paths": ["/repo"], **props},
    )


class TestWhatMayBeRenamed:
    def test_a_session_may_be(self):
        assert policy.property_for(session()) == "displayTitle"

    def test_a_project_may_be(self):
        assert policy.property_for(project()) == "displayName"

    @pytest.mark.parametrize(
        "labels", [("Message",), ("Fix", "Knowledge"), ("Entity",), ("Finding",)]
    )
    def test_nothing_else_may_be(self, labels):
        node = GraphNode(id="x", labels=labels, props={})
        assert policy.property_for(node) is None
        with pytest.raises(ValidationError, match="only projects, sessions"):
            policy.plan(node, "a new name")


class TestPlanning:
    def test_writes_the_override_not_the_derived_title(self):
        """The whole design rests on this: `title` is the ingester's field."""
        change = policy.plan(session(), "Sprint 12 retro")
        assert change == SetProperty("displayTitle", "Sprint 12 retro")
        assert change.prop != "title"

    def test_collapses_whitespace(self):
        assert policy.plan(session(), "  Sprint   12\n retro  ").value == "Sprint 12 retro"

    @pytest.mark.parametrize("blank", ["", "   ", "\n\t ", None])
    def test_an_empty_name_clears_the_override(self, blank):
        """Which is how "reset to the original" is expressed."""
        assert policy.plan(session(displayTitle="Custom"), blank) == SetProperty(
            "displayTitle", None
        )

    def test_rejects_an_overlong_name(self):
        with pytest.raises(ValidationError, match="at most"):
            policy.plan(session(), "x" * 121)

    def test_accepts_a_name_at_the_limit(self):
        assert policy.plan(session(), "x" * 120).value == "x" * 120

    def test_reports_the_current_override(self):
        assert policy.current(session()) is None
        assert policy.current(session(displayTitle="Custom")) == "Custom"


class TestDisplayedName:
    """The catalog decides which property wins, so every surface agrees."""

    def test_the_override_beats_the_derived_title(self):
        node_type = CATALOG.get("Session")
        assert node_type.title({"displayTitle": "Mine", "title": "derived"}) == "Mine"
        assert node_type.title({"title": "derived"}) == "derived"

    def test_falls_back_to_the_id_then_a_placeholder(self):
        node_type = CATALOG.get("Session")
        assert node_type.title({"id": "abc-123"}) == "abc-123"
        assert node_type.title({}) == "session"


class TestRenamingAProject:
    """A project's name is a label; its `key` is its identity. Only one moves."""

    def test_writes_the_override_not_the_derived_name(self):
        assert policy.plan(project(), "GraphRAG") == SetProperty("displayName", "GraphRAG")

    def test_the_override_beats_the_derived_name(self):
        node_type = CATALOG.get("Project")
        assert node_type.title({"displayName": "GraphRAG", "name": "graphrag"}) == "GraphRAG"
        assert node_type.title({"name": "graphrag"}) == "graphrag"

    def test_falls_back_to_the_first_path_then_a_placeholder(self):
        node_type = CATALOG.get("Project")
        assert node_type.title({"paths": ["/mnt/repo", "/home/repo"]}) == "/mnt/repo"
        assert node_type.title({}) == "project"


class TestSurvivesReingest:
    def test_the_ingester_never_writes_the_override_property(self):
        """A rename stored in `title` would vanish on the next backfill.

        The provenance loader rewrites `sess.title` on every run, so this test
        guards the property the whole feature depends on.
        """
        from src.infrastructure.neo4j_store.provenance_repository import _LOAD_SESSIONS

        assert "sess.title" in _LOAD_SESSIONS  # the ingester does own `title`
        assert "displayTitle" not in _LOAD_SESSIONS  # and never touches the override

    def test_the_ingester_never_writes_a_project_override(self):
        from src.infrastructure.neo4j_store.provenance_repository import (
            _LOAD_PROJECTS,
            _LOAD_SESSIONS,
        )

        assert "displayName" not in _LOAD_PROJECTS
        assert "displayName" not in _LOAD_SESSIONS
