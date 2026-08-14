"""Wire format. These types are the API contract; domain objects are not.

Keeping them separate means renaming a domain field is not a breaking API
change, and the OpenAPI document stays accurate for the TypeScript client.
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class OrganizationSchema(BaseModel):
    id: str = Field(description="Permanent slug; every node is stamped with it")
    name: str
    createdAt: str | None = None
    sessions: int = 0
    messages: int = 0
    knowledge: int = 0


class CreateOrganizationRequest(BaseModel):
    name: str = Field(min_length=1)
    #: Optional explicit slug; derived from the name when omitted.
    id: str | None = None


class RenameOrganizationRequest(BaseModel):
    name: str = Field(min_length=1)


class OrganizationDeletedSchema(BaseModel):
    id: str
    name: str
    nodesDeleted: int


class NodeSchema(BaseModel):
    id: str
    type: str = Field(description="Catalog type, e.g. Fix / Entity / Message")
    labels: list[str]
    name: str = Field(description="Shortened for labelling a node on the canvas")
    fullName: str = Field(
        default="",
        description="The same name, uncut — for headings, tooltips and the "
        "rename box, where a trailing '…' would be wrong or get saved.",
    )
    props: dict[str, Any] = {}
    score: float | None = None
    direct: bool | None = None
    degree: int | None = None


class EdgeSchema(BaseModel):
    source: str
    target: str
    type: str
    status: str | None = None


class FragmentSchema(BaseModel):
    nodes: list[NodeSchema] = []
    edges: list[EdgeSchema] = []
    rows: list[dict[str, Any]] = []


class CountedSchema(BaseModel):
    name: str
    count: int


class KnowledgeRefSchema(BaseModel):
    type: str
    id: str


class SessionOverviewSchema(BaseModel):
    """A session summarised from the graph, not from its first line."""

    id: str
    name: str
    openingAsk: str | None = None
    startedAt: str | None = None
    endedAt: str | None = None
    durationMinutes: int | None = None
    messages: int = 0
    userMessages: int = 0
    assistantMessages: int = 0
    project: str | None = None
    agent: str = "claude-code"
    tools: list[CountedSchema] = []
    files: list[CountedSchema] = []
    knowledge: list[KnowledgeRefSchema] = []


class NodeTypeSchema(BaseModel):
    """One catalog entry, as the client needs it to render consistently."""

    label: str
    display: str
    color: str
    shape: str
    size: int
    rank: int
    isKnowledge: bool
    recategorizable: bool
    editableCategory: bool = Field(
        description="Whether any category policy applies to this type — lets the "
        "client skip asking about types that can never have one."
    )
    renamable: bool = Field(
        description="Whether this type carries a user-editable display name."
    )
    renameProp: str | None = Field(
        default=None,
        description="The property holding that name, so the client can show "
        "'reset to the original' without knowing which type it is looking at.",
    )
    bodyProps: list[str] = []


class MetaSchema(BaseModel):
    nodeTypes: list[NodeTypeSchema]
    structuralEdges: list[str]
    categories: list[str]


class CategoryOptionSchema(BaseModel):
    value: str
    display: str
    color: str | None = None


class CategoryStateSchema(BaseModel):
    editable: bool
    dimension: Literal["label", "kind", "none"]
    current: str | None = None
    options: list[CategoryOptionSchema] = []
    allowsNew: bool = False
    reason: str | None = None


class CategoryVocabularySchema(BaseModel):
    knowledge: list[str]
    entityKinds: list[str]


class CategoryChangeRequest(BaseModel):
    id: str = Field(min_length=1)
    category: str = Field(min_length=1)


class CategoryChangeResponse(BaseModel):
    node: NodeSchema
    previous: str | None = None
    current: str | None = None
    unchanged: bool = False


class RenameRequest(BaseModel):
    id: str = Field(min_length=1)
    #: An empty title clears the override and restores the derived name.
    title: str | None = None


class RenameResponse(BaseModel):
    node: NodeSchema
    previous: str | None = None
    current: str | None = None
    cleared: bool = False


class GroupProjectsRequest(BaseModel):
    """Fold `source` into `target` — "these two are the same project"."""

    source: str = Field(min_length=1, description="The project that disappears")
    target: str = Field(min_length=1, description="The project that absorbs it")


class GroupProjectsResponse(BaseModel):
    project: NodeSchema
    absorbed: str
    pathsMoved: int = 0
    sessionsMoved: int = 0


class UngroupProjectRequest(BaseModel):
    """Lift one directory out of a project into a project of its own."""

    id: str = Field(min_length=1)
    path: str = Field(min_length=1, description="One of the project's `paths`")


class UngroupProjectResponse(BaseModel):
    #: The project the directory now has to itself.
    project: NodeSchema
    #: The project it left, as it now stands.
    remaining: NodeSchema
    path: str
    sessionsMoved: int = 0


class CypherRequest(BaseModel):
    query: str


class MarkdownUploadRequest(BaseModel):
    filename: str
    content: str


class MarkdownUploadResponse(BaseModel):
    id: str
    title: str
    counts: dict[str, int]


class LoadStatsSchema(BaseModel):
    counts: dict[str, int] = {}
    total: int = 0


class CustomizationsSchema(BaseModel):
    """Hand-made edits that a reset would discard."""

    #: Sessions and projects a human has given a name of their own.
    renamedNodes: int = 0
    recategorizedItems: int = 0
    total: int = 0


class TranscriptSourceSchema(BaseModel):
    """One coding agent the app can read history from."""

    agent: str
    label: str
    #: False when the format is known but not yet implemented.
    supported: bool
    #: True only when there is data here to read right now.
    available: bool
    location: str
    reason: str | None = None


class ImportRequest(BaseModel):
    """Load transcripts without wiping anything. Idempotent by construction."""

    sources: list[str] = []


class ImportResponse(BaseModel):
    provenance: dict[str, int] = {}
    sources: list["SourceReportSchema"] = []


class RecallHitSchema(BaseModel):
    """One result, flattened for a reader with a token budget."""

    kind: str
    title: str
    snippet: str
    score: float
    session: str | None = None
    when: str | None = None
    id: str = ""


class RecallResponse(BaseModel):
    query: str
    hits: list[RecallHitSchema] = []


class EmbeddingStatusSchema(BaseModel):
    """Search coverage for this organization, and whether it is being extended."""

    embedded: int = 0
    pending: int = 0
    running: bool = False
    searchable: bool = False
    knowledgeEmbedded: int = 0
    knowledgePending: int = 0


class EmbedRequest(BaseModel):
    """`sessions` bounds the run to the N most recent sessions. A full history
    is hours of CPU, and the newest sessions are the ones you search."""

    sessions: int | None = None


class EmbedResponse(EmbeddingStatusSchema):
    status: str = ""


class RecordRequest(BaseModel):
    """One observation an agent wants remembered.

    `title` carries the substance for every kind — it becomes the Fix's problem,
    the Decision's statement, the Procedure's task. Ids are generated server-side
    (see RecordFactory) so a caller cannot collide with an existing item.
    """

    kind: Literal["fix", "decision", "procedure", "note"]
    title: str = Field(min_length=1)
    detail: str = ""
    root_cause: str = ""
    status: str = ""
    files: list[str] = []
    steps: list[str] = []
    gotchas: list[str] = []
    alternatives: list[str] = []
    session: str | None = None


class RecordResponse(BaseModel):
    id: str
    kind: str
    title: str
    counts: dict[str, int] = {}
    #: False means it was written but is not yet searchable.
    searchable: bool = False


class ReloadResponse(LoadStatsSchema):
    """A curated reload, and the per-organization folder it read."""

    location: str = ""
    files: int = 0


class ExtractionStatusSchema(BaseModel):
    """What an extraction run would cost, before anyone commits to one."""

    available: bool = False
    reason: str | None = None
    model: str = ""
    sessions: int = 0        # sessions in this org worth extracting from
    pending: int = 0         # …of those, ones nothing has been extracted from yet


class ExtractRequest(BaseModel):
    """Bounded on purpose: `limit` has a default because this is the one action
    that spends money, and an unbounded default over hundreds of sessions is a
    bill nobody agreed to."""

    limit: int | None = 10
    session: str | None = None
    model: str | None = None


class ExtractedSessionSchema(BaseModel):
    title: str
    counts: dict[str, int] = {}


class ExtractResponse(BaseModel):
    model: str = ""
    sessions: list[ExtractedSessionSchema] = []
    knowledge: LoadStatsSchema = LoadStatsSchema()


class ResetRequest(BaseModel):
    confirm: str
    #: Which agents to ingest from. Empty means every available source.
    sources: list[str] = []


class SourceReportSchema(BaseModel):
    agent: str
    sessions: int = 0
    messages: int = 0
    filesRead: int = 0
    unparsedLines: int = 0
    error: str | None = None


class ResetResponse(BaseModel):
    provenance: dict[str, int] = {}
    sources: list[SourceReportSchema] = []
    knowledge: LoadStatsSchema
    embedding: str


class HealthSchema(BaseModel):
    status: Literal["ok", "degraded"]
    neo4j: str
    ui: str


class ErrorSchema(BaseModel):
    detail: str
    kind: str
