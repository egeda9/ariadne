/** Everything known about the selected node. */
import { useQuery } from "@tanstack/react-query";
import { CategoryControl } from "@/features/category/CategoryControl";
import { GroupingControl } from "@/features/projects/GroupingControl";
import { RenameControl } from "@/features/rename/RenameControl";
import { SessionSummary } from "./SessionSummary";
import type { Catalog } from "@/entities/graph/catalog";
import { api, keys } from "@/shared/api/endpoints";
import { useGraphStore } from "@/store/graphStore";
import { ResultTable } from "./ResultTable";

// Storage detail the user did not ask about.
const HIDDEN = new Set(["uuid", "isSidechain", "source", "canonicalId", "score", "id", "version",
  "gitBranch", "kind", "embedFailed", "displayTitle", "displayName", "key", "orgId", "agent",
  "startedAt", "endedAt", "messageCount", "title",
  // Projects show these through GroupingControl, which can also act on them.
  "paths", "pinned"]);
const DATES = new Set(["ts", "startedAt", "endedAt", "observedAt"]);

function present(key: string, value: unknown): string {
  if (Array.isArray(value)) return value.map(String).join("\n");
  if (DATES.has(key)) return String(value).replace("T", " ").slice(0, 19);
  return String(value);
}

function isEmpty(value: unknown): boolean {
  return (
    value === null ||
    value === undefined ||
    value === "" ||
    (Array.isArray(value) && value.length === 0)
  );
}

interface Props {
  catalog: Catalog;
}

export function DetailPanel({ catalog }: Props) {
  const selectedId = useGraphStore((s) => s.selectedId);
  const rows = useGraphStore((s) => s.rows);

  const detail = useQuery({
    queryKey: keys.node(selectedId ?? ""),
    queryFn: ({ signal }) => api.node(selectedId!, signal),
    enabled: Boolean(selectedId),
  });

  if (!selectedId) {
    return (
      <aside className="panel panel--right">
        {rows.length > 0 ? (
          <ResultTable rows={rows} />
        ) : (
          <p className="hint">
            Click a node to see its details. Double-click to expand its relationships.
          </p>
        )}
      </aside>
    );
  }

  if (detail.isLoading) {
    return (
      <aside className="panel panel--right">
        <p className="hint">loading…</p>
      </aside>
    );
  }

  if (detail.isError || !detail.data) {
    return (
      <aside className="panel panel--right">
        <p className="hint hint--error">{(detail.error as Error)?.message ?? "not found"}</p>
      </aside>
    );
  }

  const node = detail.data;
  const type = catalog.get(node.type);
  const entries = Object.entries(node.props).filter(
    ([key, value]) => !HIDDEN.has(key) && !isEmpty(value),
  );

  return (
    <aside className="panel panel--right">
      <span
        className="chip"
        style={{ background: `${type.color}22`, color: type.color }}
      >
        {type.display}
      </span>
      {catalog.isRenamable(node.type) ? (
        <RenameControl node={node} overrideProp={type.renameProp ?? undefined} />
      ) : (
        <h2 className="panel__title">{node.fullName || node.name}</h2>
      )}

      {catalog.hasCategory(node.type) && <CategoryControl nodeId={node.id} />}

      {node.type === "Project" && <GroupingControl node={node} />}

      {node.type === "Session" && <SessionSummary nodeId={node.id} catalog={catalog} />}

      {node.degree !== null && node.degree !== undefined && (
        <div className="field">
          <span className="field__label">connections</span>
          <span className="field__value">{node.degree}</span>
        </div>
      )}

      {entries.length ? (
        entries.map(([key, value]) => (
          <div className="field" key={key}>
            <span className="field__label">{key}</span>
            <span className="field__value">{present(key, value)}</span>
          </div>
        ))
      ) : (
        <p className="hint">(no other fields)</p>
      )}

      {rows.length > 0 && <ResultTable rows={rows} />}
    </aside>
  );
}
