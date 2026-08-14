"""Curated documents are per-organization.

They used to come from one shared `examples/` folder, read by *reload* and by
*reset* alike. So every organization you created came up holding the checkout's
sample knowledge, and resetting to clear it put it straight back — which reads
exactly like one tenant's data leaking into another's.
"""
from __future__ import annotations

import json

import pytest

from src.container import Container
from src.infrastructure.config import Settings


@pytest.fixture
def knowledge_root(tmp_path):
    """Two orgs with their own folders, and one with none at all."""
    (tmp_path / "acme").mkdir()
    (tmp_path / "acme" / "fix.json").write_text(json.dumps({
        "source": "manual",
        "fixes": [{"id": "acme-fix", "problem": "p", "root_cause": "r",
                   "fix": "f", "status": "resolved", "files": []}],
    }))
    (tmp_path / "globex").mkdir()
    (tmp_path / "globex" / "note.json").write_text(json.dumps({
        "source": "manual",
        "notes": [{"id": "globex-note", "title": "t", "content": "c"}],
    }))
    return tmp_path


@pytest.fixture
def container(knowledge_root) -> Container:
    settings = Settings(knowledge_dir=knowledge_root)
    return Container(settings=settings)


def _ids(container: Container, org_id: str) -> list[str]:
    source = container.build_documents(org_id)
    return [name for name, _doc in source.documents()]


def test_each_org_reads_only_its_own_folder(container):
    assert _ids(container, "acme") == ["fix.json"]
    assert _ids(container, "globex") == ["note.json"]


def test_an_org_without_a_folder_has_no_documents(container):
    """The state a newly created organization is in. Empty, not seeded with
    whatever the checkout happens to ship."""
    assert _ids(container, "brand-new") == []


def test_the_folder_is_reported_so_empty_is_actionable(container):
    source = container.build_documents("brand-new")

    assert source.location.endswith("brand-new")


def test_documents_can_still_be_overridden_for_tests(knowledge_root):
    """The injection seam the whole test suite depends on survives the change."""
    sentinel = object()
    container = Container(settings=Settings(knowledge_dir=knowledge_root), documents=sentinel)

    assert container.build_documents("acme") is sentinel
