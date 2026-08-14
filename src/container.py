"""The composition root.

Exactly one module knows which concrete adapter satisfies which port. Every
other module receives collaborators through its constructor, which is what makes
the whole system testable: passing fakes to `Container(...)` swaps Neo4j and
Ollama out and every service above stays byte-for-byte the same.

Both delivery mechanisms — the HTTP API and the CLI — build from here, so they
cannot drift apart.

**Tenancy.** The container exposes only what is org-agnostic: the organization
repository, the embedder, transcript parsing. Anything that reads or writes
tenant data comes from `workspace(org_id)`, which cannot be built without an
organization. See `src/workspace.py`.
"""
from __future__ import annotations

from functools import cached_property

from .domain.catalog import CATALOG, NodeTypeRegistry
from .domain.categories import CategoryResolver, default_resolver
from .domain.messages import MessageQuality
from .domain.organizations import OrgScope
from .domain.presentation import NodePresenter
from .domain.projects import GroupingPolicy
from .domain.renaming import RenamePolicy
from .infrastructure.config import Settings
from .infrastructure.documents import JsonDocumentSource
from .infrastructure.neo4j_store import (
    Neo4jConnection,
    Neo4jGraphRepository,
    Neo4jKnowledgeRepository,
    Neo4jOrganizationRepository,
    Neo4jProjectRepository,
    Neo4jProvenanceRepository,
    Neo4jVectorIndex,
)
from .infrastructure.ollama import OllamaEmbedder
from .infrastructure.tasks import SubprocessTaskLauncher
from .workspace import Workspace


class Container:
    """Lazily builds and caches the object graph.

    Adapters are constructed on first use so a CLI command that only parses
    transcripts never opens an Ollama session, and a unit test never opens a
    driver at all.
    """

    def __init__(
        self,
        settings: Settings | None = None,
        registry: NodeTypeRegistry | None = None,
        **overrides,
    ):
        self.settings = settings or Settings.from_env()
        self.registry = registry or CATALOG
        self._overrides = {k: v for k, v in overrides.items() if v is not None}

    # ------------------------------------------------------------ overrides
    def _get(self, name: str, build):
        """Return an injected collaborator if one was supplied, else build it."""
        if name in self._overrides:
            return self._overrides[name]
        return build()

    # --------------------------------------------------------------- shared
    @cached_property
    def presenter(self) -> NodePresenter:
        return NodePresenter(self.registry)

    @cached_property
    def category_resolver(self) -> CategoryResolver:
        return default_resolver(self.registry)

    @cached_property
    def rename_policy(self) -> RenamePolicy:
        return RenamePolicy(self.registry)

    @cached_property
    def grouping_policy(self) -> GroupingPolicy:
        return GroupingPolicy()

    @cached_property
    def message_quality(self) -> MessageQuality:
        """What counts as a message worth showing — one rule, three consumers."""
        return MessageQuality(min_chars=self.settings.min_message_chars)

    # ------------------------------------------- adapters (org-independent)
    @cached_property
    def connection(self) -> Neo4jConnection:
        return self._get("connection", lambda: Neo4jConnection(self.settings.neo4j))

    @cached_property
    def organizations(self):
        return self._get(
            "organizations", lambda: Neo4jOrganizationRepository(self.connection)
        )

    @cached_property
    def embedder(self):
        return self._get("embedder", lambda: OllamaEmbedder(self.settings.ollama))

    def build_documents(self, org_id: str):
        """Curated documents for one organization: `examples/<org id>/*.json`.

        Per-org rather than one shared folder, because the folder is read by
        *reload* and by *reset* alike. Shared, every organization you create is
        seeded with whatever the checkout happens to ship — and an organization
        holding another one's knowledge is the exact failure tenancy exists to
        prevent. A missing folder simply means no curated documents.
        """
        if "documents" in self._overrides:
            return self._overrides["documents"]
        return JsonDocumentSource(self.settings.knowledge_dir / org_id)

    @cached_property
    def transcript_sources(self):
        """Every agent the app knows about, whether or not it has data."""
        from .infrastructure.transcripts import build_sources

        return self._get("transcript_sources", lambda: build_sources(self.settings))

    def build_transcripts(self, agents: list[str] | None = None):
        """A reader over the chosen agents — all available ones when unset."""
        from .infrastructure.transcripts import CompositeTranscriptSource

        if "transcripts" in self._overrides:
            return self._overrides["transcripts"]
        sources = self.transcript_sources
        if agents:
            wanted = set(agents)
            sources = [s for s in sources if s.agent in wanted]
        return CompositeTranscriptSource(sources)

    @cached_property
    def transcripts(self):
        return self.build_transcripts()

    @cached_property
    def tasks(self):
        return self._get("tasks", lambda: SubprocessTaskLauncher(self.settings.root))

    # ------------------------------------------------ adapters (org-scoped)
    # Built per workspace rather than cached: the scope is part of the object.
    def build_graph(self, scope: OrgScope):
        return self._get("graph", lambda: Neo4jGraphRepository(
            self.connection,
            priority_case=self.registry.priority_case("m"),
            scope=scope,
            quality=self.message_quality,
            renamed_predicate=self.registry.rename_predicate("n"),
            node_limit=self.settings.cypher_node_limit,
            row_limit=self.settings.cypher_row_limit,
        ))

    def build_vector_index(self, scope: OrgScope):
        return self._get("vector_index", lambda: Neo4jVectorIndex(
            self.connection, scope=scope, quality=self.message_quality
        ))

    def build_knowledge_index(self, scope: OrgScope):
        """The second vector index, over the distilled layer."""
        from .infrastructure.neo4j_store.knowledge_index import Neo4jKnowledgeIndex

        return self._get("knowledge_index",
                         lambda: Neo4jKnowledgeIndex(self.connection, scope=scope))

    def build_knowledge_repository(self, scope: OrgScope):
        return self._get("knowledge_repository",
                         lambda: Neo4jKnowledgeRepository(self.connection, scope=scope))

    def build_provenance(self, scope: OrgScope):
        return self._get("provenance",
                         lambda: Neo4jProvenanceRepository(self.connection, scope=scope))

    def build_project_grouping(self, scope: OrgScope):
        return self._get("project_grouping",
                         lambda: Neo4jProjectRepository(self.connection, scope=scope))

    # ------------------------------------------------------------ workspace
    def workspace(self, org_id: str) -> Workspace:
        """Every tenant-facing service, scoped to one organization."""
        return Workspace(container=self, scope=OrgScope(org_id))

    # ------------------------------------------------------------- lifecycle
    def close(self) -> None:
        connection = self.__dict__.get("connection")
        if connection is not None and hasattr(connection, "close"):
            connection.close()
