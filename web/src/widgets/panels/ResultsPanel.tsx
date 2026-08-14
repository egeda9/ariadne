/**
 * The result cards. Also the category filter: the knowledge view is only useful
 * if you can narrow it to the kind of thing you're looking for.
 */
import { useMemo, useState } from "react";
import { useShallow } from "zustand/react/shallow";
import type { Catalog } from "@/entities/graph/catalog";
import type { GraphNode } from "@/shared/api/types";
import { useGraphStore } from "@/store/graphStore";
import { Highlight } from "@/shared/ui/Highlight";

interface Props {
  catalog: Catalog;
  highlight?: string;
}

export function ResultsPanel({ catalog, highlight }: Props) {
  const { results, nodes, selectedId } = useGraphStore(
    useShallow((s) => ({ results: s.results, nodes: s.nodes, selectedId: s.selectedId })),
  );
  const select = useGraphStore((s) => s.select);
  const hideResults = useGraphStore((s) => s.hideResults);
  const [filter, setFilter] = useState<string | null>(null);

  const items = useMemo(
    () => (results?.ids ?? []).map((id) => nodes[id]).filter((n): n is GraphNode => Boolean(n)),
    [results, nodes],
  );

  const counts = useMemo(() => {
    const tally = new Map<string, number>();
    for (const item of items) tally.set(item.type, (tally.get(item.type) ?? 0) + 1);
    return [...tally.entries()].sort((a, b) => catalog.get(a[0]).rank - catalog.get(b[0]).rank);
  }, [items, catalog]);

  if (!results || items.length === 0) return null;

  const visible = filter ? items.filter((item) => item.type === filter) : items;

  return (
    <section className="panel panel--left" aria-label={results.title}>
      <header className="panel__head">
        <h3 className="panel__eyebrow">
          {results.title} · {visible.length}
          {filter ? ` of ${items.length}` : ""}
        </h3>
        <button type="button" className="icon-button" onClick={hideResults} title="Close">
          ✕
        </button>
      </header>

      {counts.length > 1 && (
        <div className="filters" role="group" aria-label="Filter by category">
          <button
            type="button"
            className={`filter ${filter === null ? "filter--on" : ""}`}
            onClick={() => setFilter(null)}
          >
            All {items.length}
          </button>
          {counts.map(([type, count]) => {
            const meta = catalog.get(type);
            return (
              <button
                key={type}
                type="button"
                className={`filter ${filter === type ? "filter--on" : ""}`}
                style={
                  filter === type
                    ? { borderColor: meta.color, color: meta.color }
                    : undefined
                }
                onClick={() => setFilter(filter === type ? null : type)}
              >
                {meta.display} {count}
              </button>
            );
          })}
        </div>
      )}

      <ul className="cards">
        {visible.map((item) => {
          const meta = catalog.get(item.type);
          const body = catalog.body(item);
          const session = item.props.session;
          return (
            <li key={item.id}>
              <button
                type="button"
                className={[
                  "card",
                  item.id === selectedId ? "card--selected" : "",
                  item.direct === true ? "card--match" : item.direct === false ? "card--related" : "",
                ]
                  .filter(Boolean)
                  .join(" ")}
                onClick={() => select(item.id)}
              >
                <span
                  className="chip"
                  style={{ background: `${meta.color}22`, color: meta.color }}
                >
                  {meta.display}
                </span>
                {item.direct !== null && item.direct !== undefined && (
                  <span className={`tag tag--${item.direct ? "match" : "related"}`}>
                    {item.direct ? "text match" : "related"}
                  </span>
                )}
                <span
                  className="card__title"
                  /* The card shows the short name; hovering gives the whole one. */
                  title={(item.fullName || item.name).replace(/^(user|assistant):\s*/i, "")}
                >
                  <Highlight text={item.name.replace(/^(user|assistant):\s*/i, "")} term={highlight} />
                </span>
                {body && (
                  <span className="card__snippet">
                    <Highlight text={body} term={highlight} />
                  </span>
                )}
                {(typeof session === "string" || item.score != null) && (
                  <span className="card__meta">
                    {typeof session === "string" ? `in: ${session}` : ""}
                    {typeof session === "string" && item.score != null ? " · " : ""}
                    {item.score != null ? `score ${item.score}` : ""}
                  </span>
                )}
              </button>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
