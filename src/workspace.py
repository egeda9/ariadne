"""A Workspace: every service, already scoped to one organization.

This is the structural half of the tenancy guarantee. The container can hand out
*unscoped* things — the org repository, the embedder, transcript parsing — but
anything that touches tenant data is only reachable through a workspace, and a
workspace cannot be built without an org id.

So the question "did I remember to filter by org?" never arises at a call site.
There is no unscoped `ExplorationService` to call.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property

from .application.categorization import CategoryService
from .application.cypher import CypherService
from .application.embedding import EmbeddingBackfillService
from .application.exploration import ExplorationService
from .application.knowledge import KnowledgeService, MarkdownNoteFactory
from .application.maintenance import MaintenanceService
from .application.projects import ProjectService
from .application.renaming import RenameService
from .application.search import SearchService
from .domain.organizations import OrgScope


@dataclass(frozen=True)
class Workspace:
    """The org-scoped service set. Built per request; cheap — it only wires."""

    container: "object"  # src.container.Container, untyped to avoid a cycle
    scope: OrgScope

    @property
    def org_id(self) -> str:
        return self.scope.org_id

    # ---- adapters, scoped -------------------------------------------------
    @cached_property
    def graph(self):
        return self.container.build_graph(self.scope)

    @cached_property
    def vector_index(self):
        return self.container.build_vector_index(self.scope)

    @cached_property
    def knowledge_index(self):
        return self.container.build_knowledge_index(self.scope)

    @cached_property
    def knowledge_repository(self):
        return self.container.build_knowledge_repository(self.scope)

    @cached_property
    def provenance(self):
        return self.container.build_provenance(self.scope)

    @cached_property
    def project_grouping(self):
        return self.container.build_project_grouping(self.scope)

    # ---- services ---------------------------------------------------------
    @cached_property
    def exploration(self) -> ExplorationService:
        c = self.container
        return ExplorationService(
            self.graph, c.presenter, c.registry, expand_limit=c.settings.expand_limit
        )

    @cached_property
    def search(self) -> SearchService:
        c = self.container
        return SearchService(
            c.embedder, self.vector_index, c.presenter, default_k=c.settings.search_k,
            knowledge_index=self.knowledge_index,
        )

    @cached_property
    def categories(self) -> CategoryService:
        c = self.container
        return CategoryService(self.graph, self.graph, c.category_resolver, c.presenter)

    @cached_property
    def rename(self) -> RenameService:
        c = self.container
        return RenameService(self.graph, self.graph, c.rename_policy, c.presenter)

    @cached_property
    def projects(self) -> ProjectService:
        c = self.container
        return ProjectService(
            self.graph, self.project_grouping, c.grouping_policy, c.presenter
        )

    @cached_property
    def knowledge(self) -> KnowledgeService:
        c = self.container
        return KnowledgeService(
            self.knowledge_repository,
            c.build_documents(self.org_id),
            MarkdownNoteFactory(c.settings.max_message_chars),
            # Recorded knowledge is embedded immediately: an item that is not
            # searchable is not yet a memory. One item, so one embedding call.
            embed=lambda: self.knowledge_backfill.run().embedded,
        )

    @cached_property
    def cypher(self) -> CypherService:
        return CypherService(self.graph, self.container.presenter)

    @cached_property
    def maintenance(self) -> MaintenanceService:
        c = self.container
        return MaintenanceService(
            c.transcripts, self.provenance, self.knowledge, self.graph, c.tasks,
            org_id=self.org_id, index=self.vector_index,
            knowledge_index=self.knowledge_index,
        )

    def transcripts_for(self, agents: list[str] | None):
        """A reader over the chosen agents, for an ingest that names its sources."""
        return self.container.build_transcripts(agents)

    @cached_property
    def embedding_backfill(self) -> EmbeddingBackfillService:
        return EmbeddingBackfillService(self.container.embedder, self.vector_index)

    @cached_property
    def knowledge_backfill(self) -> EmbeddingBackfillService:
        """The same backfill, pointed at the distilled layer.

        Same service because the job is identical — find what has no vector,
        embed it, store it, resume cleanly. Only the index differs.
        """
        return EmbeddingBackfillService(self.container.embedder, self.knowledge_index)

    def knowledge_extractor(self, model: str | None = None):
        """Claude-backed extraction, scoped like everything else here.

        Built on demand rather than cached: the model can vary per call (cheap
        for a bulk pass, careful for a single session). Imported lazily so the
        CLI and the tests still load without the Anthropic SDK installed.
        """
        from .infrastructure.extraction import ClaudeKnowledgeExtractor

        c = self.container
        return ClaudeKnowledgeExtractor(c.connection, c.settings, self.scope, model)
