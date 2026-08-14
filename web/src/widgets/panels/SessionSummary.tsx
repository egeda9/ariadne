/**
 * What a session was about.
 *
 * The stored title is the first 70 characters of whatever was typed first,
 * which for a 300-message debugging run says nothing. This shows the facts that
 * do: the opening ask in full, how long it ran, the shape of the work (tool
 * mix), where it happened (files), and what was distilled from it.
 */
import { useQuery } from "@tanstack/react-query";
import { api, keys } from "@/shared/api/endpoints";
import type { Catalog } from "@/entities/graph/catalog";

function duration(minutes?: number | null): string | null {
  if (minutes === null || minutes === undefined) return null;
  if (minutes < 60) return `${minutes} min`;
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  return rest ? `${hours}h ${rest}m` : `${hours}h`;
}

function when(value?: string | null): string | null {
  return value ? value.replace("T", " ").slice(0, 16) : null;
}

interface Props {
  nodeId: string;
  catalog: Catalog;
}

export function SessionSummary({ nodeId, catalog }: Props) {
  const overview = useQuery({
    queryKey: keys.session(nodeId),
    queryFn: ({ signal }) => api.session(nodeId, signal),
  });

  if (overview.isLoading) return <p className="hint">reading the session…</p>;
  if (overview.isError || !overview.data) return null;

  const s = overview.data;
  const span = duration(s.durationMinutes);
  const busiest = Math.max(1, ...s.tools.map((t) => t.count));

  return (
    <section className="summary">
      {s.openingAsk && (
        <div className="summary__ask">
          <span className="field__label">What was asked</span>
          <p>{s.openingAsk}</p>
        </div>
      )}

      <dl className="summary__stats">
        <div>
          <dt>Messages</dt>
          <dd>
            {s.messages}
            <span className="summary__sub">
              {s.userMessages} you · {s.assistantMessages} agent
            </span>
          </dd>
        </div>
        {span && (
          <div>
            <dt>Ran for</dt>
            <dd>
              {span}
              {when(s.startedAt) && <span className="summary__sub">from {when(s.startedAt)}</span>}
            </dd>
          </div>
        )}
        {s.project && (
          <div>
            <dt>Project</dt>
            <dd>
              {s.project}
              <span className="summary__sub">{s.agent}</span>
            </dd>
          </div>
        )}
      </dl>

      {s.tools.length > 0 && (
        <div className="summary__block">
          <span className="field__label">How it worked</span>
          <ul className="bars">
            {s.tools.map((tool) => (
              <li key={tool.name}>
                <span className="bars__name">{tool.name}</span>
                <span className="bars__track">
                  <span
                    className="bars__fill"
                    style={{ width: `${Math.round((tool.count / busiest) * 100)}%` }}
                  />
                </span>
                <span className="bars__count">{tool.count}</span>
              </li>
            ))}
          </ul>
        </div>
      )}

      {s.files.length > 0 && (
        <div className="summary__block">
          <span className="field__label">Files it touched</span>
          <ul className="summary__files">
            {s.files.map((file) => (
              <li key={file.name}>
                <span className="summary__file">{file.name}</span>
                <span className="summary__sub">{file.count}</span>
              </li>
            ))}
          </ul>
        </div>
      )}

      <div className="summary__block">
        <span className="field__label">Knowledge captured</span>
        {s.knowledge.length ? (
          <ul className="summary__knowledge">
            {s.knowledge.map((item) => {
              const type = catalog.get(item.type);
              return (
                <li key={item.id}>
                  <span
                    className="chip"
                    style={{ background: `${type.color}22`, color: type.color }}
                  >
                    {type.display}
                  </span>
                  <span className="summary__file">{item.id}</span>
                </li>
              );
            })}
          </ul>
        ) : (
          <p className="hint">
            Nothing distilled from this session yet — run{" "}
            <code>python extract.py --session {s.id}</code>
          </p>
        )}
      </div>
    </section>
  );
}
