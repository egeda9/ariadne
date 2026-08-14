/**
 * Every endpoint, as a typed function. Components call these; they never build
 * URLs. Renaming a route is a one-line change here.
 */
import { http, query } from "./client";
import type {
  CategoryChange,
  CategoryState,
  CategoryVocabulary,
  Customizations,
  EmbeddingStatus,
  EmbedReport,
  ExtractionStatus,
  ExtractReport,
  GraphFragment,
  GraphNode,
  Health,
  ImportReport,
  MarkdownUpload,
  Meta,
  Organization,
  OrganizationDeleted,
  ProjectGrouped,
  ProjectUngrouped,
  ReloadReport,
  Rename,
  ResetReport,
  SessionOverview,
  TranscriptSource,
} from "./types";

export const api = {
  orgs: {
    list: (signal?: AbortSignal) => http.orgs.get<Organization[]>("/api/orgs", signal),
    create: (name: string, id?: string, signal?: AbortSignal) =>
      http.orgs.post<Organization>("/api/orgs", { name, id }, signal),
    rename: (id: string, name: string, signal?: AbortSignal) =>
      http.orgs.post<Organization>(`/api/orgs/${encodeURIComponent(id)}/rename`,
        { name }, signal),
    remove: (id: string, confirm: string, signal?: AbortSignal) =>
      http.orgs.delete<OrganizationDeleted>(
        `/api/orgs/${encodeURIComponent(id)}${query({ confirm })}`, signal),
  },

  meta: (signal?: AbortSignal) => http.get<Meta>("/api/meta/node-types", signal),

  health: (signal?: AbortSignal) => http.get<Health>("/api/health", signal),

  seed: (signal?: AbortSignal) => http.get<GraphFragment>("/api/seed", signal),

  knowledge: (signal?: AbortSignal) => http.get<GraphFragment>("/api/knowledge", signal),

  expand: (id: string, limit = 40, signal?: AbortSignal) =>
    http.get<GraphFragment>(`/api/expand${query({ id, limit })}`, signal),

  session: (id: string, signal?: AbortSignal) =>
    http.get<SessionOverview>(`/api/session${query({ id })}`, signal),

  node: (id: string, signal?: AbortSignal) =>
    http.get<GraphNode>(`/api/node${query({ id })}`, signal),

  search: (q: string, k = 12, signal?: AbortSignal) =>
    http.get<GraphFragment>(`/api/search${query({ q, k })}`, signal),

  cypher: (queryText: string, signal?: AbortSignal) =>
    http.post<GraphFragment>("/api/cypher", { query: queryText }, signal),

  categoryState: (id: string, signal?: AbortSignal) =>
    http.get<CategoryState>(`/api/category${query({ id })}`, signal),

  categoryVocabulary: (signal?: AbortSignal) =>
    http.get<CategoryVocabulary>("/api/categories", signal),

  changeCategory: (id: string, category: string, signal?: AbortSignal) =>
    http.post<CategoryChange>("/api/category", { id, category }, signal),

  rename: (id: string, title: string | null, signal?: AbortSignal) =>
    http.post<Rename>("/api/rename", { id, title }, signal),

  groupProjects: (source: string, target: string, signal?: AbortSignal) =>
    http.post<ProjectGrouped>("/api/projects/group", { source, target }, signal),

  ungroupProject: (id: string, path: string, signal?: AbortSignal) =>
    http.post<ProjectUngrouped>("/api/projects/ungroup", { id, path }, signal),

  loadMarkdown: (filename: string, content: string, signal?: AbortSignal) =>
    http.post<MarkdownUpload>("/api/load-md", { filename, content }, signal),

  reloadKnowledge: (signal?: AbortSignal) =>
    http.post<ReloadReport>("/api/reload-knowledge", undefined, signal),

  sources: (signal?: AbortSignal) => http.get<TranscriptSource[]>("/api/sources", signal),

  customizations: (signal?: AbortSignal) =>
    http.get<Customizations>("/api/customizations", signal),

  importTranscripts: (sources: string[] = [], signal?: AbortSignal) =>
    http.post<ImportReport>("/api/import", { sources }, signal),

  reset: (confirm: string, sources: string[] = [], signal?: AbortSignal) =>
    http.post<ResetReport>("/api/reset", { confirm, sources }, signal),

  extractionStatus: (signal?: AbortSignal) =>
    http.get<ExtractionStatus>("/api/extract", signal),

  extract: (limit: number | null, model?: string, signal?: AbortSignal) =>
    http.post<ExtractReport>("/api/extract", { limit, model }, signal),

  embeddingStatus: (signal?: AbortSignal) =>
    http.get<EmbeddingStatus>("/api/embed", signal),

  startEmbedding: (sessions: number | null, signal?: AbortSignal) =>
    http.post<EmbedReport>("/api/embed", { sessions }, signal),
};

/** Query keys in one place, so invalidation can't typo its way to a no-op. */
export const keys = {
  orgs: ["orgs"] as const,
  meta: ["meta"] as const,
  health: ["health"] as const,
  customizations: ["customizations"] as const,
  sources: ["sources"] as const,
  seed: ["seed"] as const,
  knowledge: ["knowledge"] as const,
  extraction: ["extraction"] as const,
  embedding: ["embedding"] as const,
  node: (id: string) => ["node", id] as const,
  session: (id: string) => ["session", id] as const,
  categoryState: (id: string) => ["category", id] as const,
  categoryVocabulary: ["categories"] as const,
  search: (q: string, k: number) => ["search", q, k] as const,
};
