/**
 * Which coding agents to ingest from.
 *
 * Listed rather than inferred, and *every* known agent is shown — including
 * ones with no data and one that isn't supported yet. A source you can't see
 * looks like an oversight; a source shown as unavailable, with the reason,
 * is an answer.
 */
import { useQuery } from "@tanstack/react-query";
import { api, keys } from "@/shared/api/endpoints";

interface Props {
  selected: string[];
  onChange: (agents: string[]) => void;
}

export function SourcePicker({ selected, onChange }: Props) {
  const sources = useQuery({
    queryKey: keys.sources,
    queryFn: ({ signal }) => api.sources(signal),
    staleTime: 0,
  });

  if (sources.isLoading) return <p className="hint">checking transcript sources…</p>;
  if (sources.isError || !sources.data) return null;

  const usable = sources.data.filter((s) => s.supported && s.available);
  const toggle = (agent: string) =>
    onChange(
      selected.includes(agent)
        ? selected.filter((a) => a !== agent)
        : [...selected, agent],
    );

  return (
    <div className="sources">
      <span className="field__label">Load transcripts from</span>
      <ul className="sources__list">
        {sources.data.map((source) => {
          const disabled = !source.supported || !source.available;
          // An empty selection means "every available source" — so an
          // untouched dialog still does the obvious thing.
          const checked = disabled
            ? false
            : selected.length === 0 || selected.includes(source.agent);
          return (
            <li key={source.agent} className={disabled ? "sources__item--off" : ""}>
              <label>
                <input
                  type="checkbox"
                  checked={checked}
                  disabled={disabled}
                  onChange={() => {
                    // First interaction turns the implicit "all" into an
                    // explicit list, so unticking one is not a no-op.
                    if (selected.length === 0) {
                      onChange(usable.map((s) => s.agent).filter((a) => a !== source.agent));
                    } else {
                      toggle(source.agent);
                    }
                  }}
                />
                <span className="sources__name">{source.label}</span>
                <span className="sources__state">
                  {!source.supported
                    ? "not supported yet"
                    : source.available
                      ? source.location
                      : "no data found"}
                </span>
              </label>
              {!source.supported && source.reason && (
                <p className="hint sources__reason">{source.reason}</p>
              )}
            </li>
          );
        })}
      </ul>
      {usable.length === 0 && (
        <p className="hint hint--error">
          No readable transcript source found — a rebuild would import nothing.
        </p>
      )}
    </div>
  );
}
