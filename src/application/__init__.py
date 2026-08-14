"""Application layer — one module per use case.

Services orchestrate ports to satisfy a request. They contain no Cypher, no
HTTP, and no framework imports: everything they collaborate with arrives through
the constructor (Dependency Injection), which is what lets the same service back
the HTTP API, the CLI commands and the test-suite fakes.
"""

from .categorization import CategoryChanged, CategoryService
from .cypher import CypherService, ReadOnlyQuery
from .embedding import EmbeddingBackfillService, EmbeddingReport
from .exploration import ExplorationService
from .knowledge import KnowledgeService, MarkdownNoteFactory, NoteIngested
from .maintenance import RESET_CONFIRMATION, MaintenanceService, ResetReport
from .renaming import Renamed, RenameService
from .search import SearchService

__all__ = [
    "RESET_CONFIRMATION",
    "CategoryChanged",
    "CategoryService",
    "CypherService",
    "EmbeddingBackfillService",
    "EmbeddingReport",
    "ExplorationService",
    "KnowledgeService",
    "MaintenanceService",
    "MarkdownNoteFactory",
    "NoteIngested",
    "ReadOnlyQuery",
    "RenameService",
    "Renamed",
    "ResetReport",
    "SearchService",
]
