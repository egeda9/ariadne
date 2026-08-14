/**
 * What a reset actually costs you.
 *
 * "Custom changes will be lost" is easy to click past. Counting them makes the
 * warning concrete — and when there is nothing to lose, saying so plainly is
 * more honest than a scary sentence that doesn't apply.
 */
import { useQuery } from "@tanstack/react-query";
import { api, keys } from "@/shared/api/endpoints";
import { SourcePicker } from "./SourcePicker";

interface Props {
  sources: string[];
  onSourcesChange: (agents: string[]) => void;
}

export function ResetWarning({ sources, onSourcesChange }: Props) {
  // Always refetch: a count read minutes ago is exactly the one you'd regret.
  const counts = useQuery({
    queryKey: keys.customizations,
    queryFn: ({ signal }) => api.customizations(signal),
    staleTime: 0,
    gcTime: 0,
  });

  const data = counts.data;
  const lines: string[] = [];
  if (data?.renamedNodes) {
    lines.push(
      `${data.renamedNodes} renamed session/project${data.renamedNodes === 1 ? "" : "s"}`,
    );
  }
  if (data?.recategorizedItems) {
    lines.push(
      `${data.recategorizedItems} re-categorized item${
        data.recategorizedItems === 1 ? "" : "s"
      }`,
    );
  }

  return (
    <>
      <SourcePicker selected={sources} onChange={onSourcesChange} />

      <p>This deletes this organization's graph, then rebuilds:</p>
      <ul>
        <li>provenance from the transcript sources you chose</li>
        <li>
          the knowledge base from <code>examples/*.json</code>
        </li>
        <li>embeddings, in the background (search fills in over minutes)</li>
      </ul>

      <div className="warning">
        <strong>Every change you made by hand is lost.</strong>
        {counts.isLoading && <p className="hint">checking what you'd lose…</p>}
        {lines.length > 0 && (
          <ul>
            {lines.map((line) => (
              <li key={line}>{line}</li>
            ))}
            <li>any entity kinds you changed</li>
          </ul>
        )}
        {data && lines.length === 0 && (
          <p>
            Nothing is renamed or re-categorized right now, so there is little to
            lose beyond any entity kinds you changed.
          </p>
        )}
        <p>
          These revert to whatever your transcripts and <code>examples/*.json</code>{" "}
          say. Renames and categories cannot be recovered afterwards.
        </p>
      </div>
    </>
  );
}
