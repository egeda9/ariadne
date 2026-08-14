"""The MCP interface: tool surface and tenancy.

Kept at the interface layer — the retrieval itself is covered by the recall and
search tests. What matters here is that the tools are declared the way a client
will read them, and that org resolution cannot fall through to a default.
"""
from __future__ import annotations

import asyncio

import pytest

from src.container import Container
from src.infrastructure.config import Settings

pytest.importorskip("mcp", reason="the MCP server is an optional delivery mechanism")

from src.interfaces.mcp import build  # noqa: E402


@pytest.fixture
def server(parts, monkeypatch):
    monkeypatch.delenv("GRAPHRAG_ORG", raising=False)
    return build(Container(settings=Settings(), **parts))


def _tools(server):
    return {t.name: t for t in asyncio.run(server.list_tools())}


def _call(server, name, **args) -> str:
    result = asyncio.run(server.call_tool(name, args))
    # The SDK returns (content, structured) or a content list depending on shape;
    # normalise to the text a client would actually show the model.
    blocks = result[0] if isinstance(result, tuple) else result
    return "\n".join(getattr(b, "text", str(b)) for b in blocks)


def test_exposes_the_read_tools(server):
    """Read side. The write side is covered in TestWriteBack below."""
    assert {"recall", "organizations", "coverage"} <= set(_tools(server))


def test_recall_declares_the_schema_a_client_reads(server):
    schema = _tools(server)["recall"].input_schema

    assert schema["required"] == ["question"]
    assert set(schema["properties"]) == {"question", "k", "org"}


def test_descriptions_say_when_to_call_not_just_what(server):
    """A model decides from the description; "searches history" doesn't help it."""
    for name in ("recall", "coverage"):
        assert "when" in (_tools(server)[name].description or "").lower()


def test_no_org_is_refused_with_the_available_ones(server):
    """No implicit default — an ambiguous tenant answers the wrong project."""
    text = _call(server, "recall", question="anything")

    assert "no organization given" in text
    assert "acme" in text and "globex" in text  # the fixtures' orgs


def test_an_unknown_org_is_reported_not_raised(server):
    """A tool error should read as a sentence, not surface as a stack trace."""
    text = _call(server, "recall", question="anything", org="nope")

    assert "cannot search" in text


def test_organizations_marks_the_env_default(server, monkeypatch):
    monkeypatch.setenv("GRAPHRAG_ORG", "globex")

    text = _call(server, "organizations")

    assert "acme: Acme" in text
    assert "(default)" in text.split("globex")[1].split("\n")[0]


def test_empty_recall_says_so_without_overclaiming(server, parts):
    """"Nothing found" must not read as "this never happened"."""
    parts["vector_index"].embedded = 1
    parts["vector_index"]._hits = []
    parts["knowledge_index"]._hits = []

    text = _call(server, "recall", question="anything", org="acme")

    assert "Nothing found" in text
    assert "not proof" in text or "Do not treat it as proof" in text


class TestWriteBack:
    """The record_* tools — the half that makes this a memory, not an archive."""

    def test_exposes_the_write_tools(self, server):
        assert {"record_fix", "record_decision", "record_howto"} <= set(_tools(server))

    def test_record_fix_requires_the_substance(self, server):
        schema = _tools(server)["record_fix"].input_schema

        assert set(schema["required"]) == {"problem", "root_cause", "fix"}

    def test_records_and_reports_the_generated_id(self, server, parts):
        text = _call(server, "record_fix", org="acme", problem="loader died halfway",
                     root_cause="no try/catch", fix="wrapped the connect")

        assert "Recorded fix" in text
        assert "loader-died-halfway" in text          # id is derived, not invented
        document = parts["knowledge_repository"].documents[-1]
        assert document["source"] == "agent:fix"
        assert document["fixes"][0]["problem"] == "loader died halfway"

    def test_uses_the_document_key_the_loader_reads(self, server, parts):
        """Naive pluralisation gives "fixs", which the loader silently ignores —
        it reported success while writing nothing."""
        _call(server, "record_fix", org="acme", problem="p", root_cause="r", fix="f")

        assert "fixes" in parts["knowledge_repository"].documents[-1]
        assert "fixs" not in parts["knowledge_repository"].documents[-1]

    def test_each_kind_lands_under_its_own_key(self, server, parts):
        _call(server, "record_decision", org="acme", statement="use Neo4j", rationale="graph + vectors")
        assert "decisions" in parts["knowledge_repository"].documents[-1]

        _call(server, "record_howto", org="acme", task="rebuild the index", steps=["a", "b"])
        assert "procedures" in parts["knowledge_repository"].documents[-1]

    def test_a_write_that_stored_nothing_is_not_reported_as_success(self, parts):
        """The loader skips keys it doesn't recognise, so a shape bug is silent."""
        from src.application.knowledge import KnowledgeService, MarkdownNoteFactory, RecordFactory
        from src.domain.errors import ValidationError

        class Deaf:
            def load(self, document):
                from src.domain.graph import LoadStats
                return LoadStats()  # wrote nothing

        service = KnowledgeService(Deaf(), parts["documents"], MarkdownNoteFactory(), RecordFactory())
        with pytest.raises(ValidationError):
            service.record("fix", {"title": "t", "detail": "d"})

    def test_an_unknown_kind_is_refused(self, parts):
        from src.application.knowledge import RecordFactory
        from src.domain.errors import ValidationError

        with pytest.raises(ValidationError):
            RecordFactory().build("insight", {"title": "t"})

    def test_a_title_is_required_because_it_is_how_it_is_found(self, parts):
        from src.application.knowledge import RecordFactory
        from src.domain.errors import ValidationError

        with pytest.raises(ValidationError):
            RecordFactory().build("fix", {"detail": "no title"})
