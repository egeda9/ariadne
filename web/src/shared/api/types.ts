/**
 * The API contract, mirrored from `src/interfaces/http/schemas.py`.
 *
 * One module owns the wire shapes; nothing else in the client re-declares them.
 * If the server's OpenAPI document and this file disagree, this file is wrong.
 */

export type NodeTypeLabel = string;

export interface Organization {
  id: string;
  name: string;
  createdAt?: string | null;
  sessions: number;
  messages: number;
  knowledge: number;
}

export interface OrganizationDeleted {
  id: string;
  name: string;
  nodesDeleted: number;
}

export interface GraphNode {
  id: string;
  /** Catalog type — drives colour, shape and display name. */
  type: NodeTypeLabel;
  labels: string[];
  /** Shortened for labelling — what the canvas and the cards show. */
  name: string;
  /** The same name uncut: headings, tooltips, and the rename box. */
  fullName?: string | null;
  props: Record<string, unknown>;
  score?: number | null;
  direct?: boolean | null;
  degree?: number | null;
}

export interface Counted {
  name: string;
  count: number;
}

export interface SessionOverview {
  id: string;
  name: string;
  openingAsk?: string | null;
  startedAt?: string | null;
  endedAt?: string | null;
  durationMinutes?: number | null;
  messages: number;
  userMessages: number;
  assistantMessages: number;
  project?: string | null;
  agent: string;
  tools: Counted[];
  files: Counted[];
  knowledge: { type: string; id: string }[];
}

export interface GraphEdge {
  source: string;
  target: string;
  type: string;
  status?: string | null;
}

export interface GraphFragment {
  nodes: GraphNode[];
  edges: GraphEdge[];
  rows: Record<string, unknown>[];
}

export interface NodeType {
  label: NodeTypeLabel;
  display: string;
  color: string;
  shape: string;
  size: number;
  rank: number;
  isKnowledge: boolean;
  recategorizable: boolean;
  /** Whether any category dimension applies — false for Message, Session, … */
  editableCategory: boolean;
  /** Whether this type carries a user-editable display name. */
  renamable: boolean;
  /** The property that name is stored in — null when the type isn't renamable. */
  renameProp: string | null;
  bodyProps: string[];
}

export interface Meta {
  nodeTypes: NodeType[];
  structuralEdges: string[];
  categories: string[];
}

export interface CategoryOption {
  value: string;
  display: string;
  color?: string | null;
}

export interface CategoryState {
  editable: boolean;
  dimension: "label" | "kind" | "none";
  current?: string | null;
  options: CategoryOption[];
  allowsNew: boolean;
  reason?: string | null;
}

export interface CategoryVocabulary {
  knowledge: string[];
  entityKinds: string[];
}

export interface CategoryChange {
  node: GraphNode;
  previous?: string | null;
  current?: string | null;
  unchanged: boolean;
}

export interface Rename {
  node: GraphNode;
  previous?: string | null;
  current?: string | null;
  cleared: boolean;
}

export interface LoadStats {
  counts: Record<string, number>;
  total: number;
}

export interface MarkdownUpload {
  id: string;
  title: string;
  counts: Record<string, number>;
}

export interface ProjectGrouped {
  project: GraphNode;
  absorbed: string;
  pathsMoved: number;
  sessionsMoved: number;
}

export interface ProjectUngrouped {
  project: GraphNode;
  remaining: GraphNode;
  path: string;
  sessionsMoved: number;
}

export interface Customizations {
  renamedNodes: number;
  recategorizedItems: number;
  total: number;
}

export interface TranscriptSource {
  agent: string;
  label: string;
  /** False when the format is known but not yet implemented. */
  supported: boolean;
  /** True only when there is data to read right now. */
  available: boolean;
  location: string;
  reason?: string | null;
}

export interface SourceReport {
  agent: string;
  sessions: number;
  messages: number;
  filesRead: number;
  unparsedLines: number;
  error?: string | null;
}

export interface ImportReport {
  provenance: Record<string, number>;
  sources: SourceReport[];
}

/** Search coverage for this org, and whether a backfill is extending it. */
export interface EmbeddingStatus {
  embedded: number;
  pending: number;
  running: boolean;
  searchable: boolean;
  knowledgeEmbedded: number;
  knowledgePending: number;
}

export interface EmbedReport extends EmbeddingStatus {
  status: string;
}

/** A curated reload, and the per-org folder it read. */
export interface ReloadReport extends LoadStats {
  location: string;
  files: number;
}

/** What an extraction run would cover — answered without calling Claude. */
export interface ExtractionStatus {
  available: boolean;
  reason: string | null;
  model: string;
  sessions: number;
  pending: number;
}

export interface ExtractedSession {
  title: string;
  counts: Record<string, number>;
}

export interface ExtractReport {
  model: string;
  sessions: ExtractedSession[];
  knowledge: LoadStats;
}

export interface ResetReport {
  sources: SourceReport[];
  provenance: Record<string, number>;
  knowledge: LoadStats;
  embedding: string;
}

export interface Health {
  status: "ok" | "degraded";
  neo4j: string;
  ui: string;
}
