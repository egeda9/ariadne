/**
 * Making an organization searchable, on demand.
 *
 * Semantic search matches vectors, so an organization with no embeddings finds
 * nothing no matter what you type. Building them is local and free but slow —
 * roughly two seconds per message on CPU — which is why this is a bounded,
 * explicit action with an honest estimate rather than something that quietly
 * happens on import.
 *
 * The run is detached: it survives this dialog, the page, and the server. While
 * it is in flight the dialog polls, so you can watch coverage climb.
 */
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, keys } from "@/shared/api/endpoints";
import { ConfirmDialog } from "@/shared/ui/ConfirmDialog";

/** Measured on a 4-core CPU with nomic-embed-text. Good enough to set expectations. */
const SECONDS_PER_MESSAGE = 2.3;

function humanise(messages: number): string {
  const seconds = messages * SECONDS_PER_MESSAGE;
  if (seconds < 90) return `${Math.round(seconds)} sec`;
  if (seconds < 5400) return `${Math.round(seconds / 60)} min`;
  return `${(seconds / 3600).toFixed(1)} h`;
}

interface Props {
  open: boolean;
  busy: boolean;
  onCancel: () => void;
  onConfirm: (sessions: number | null) => void;
}

export function EmbedDialog({ open, busy, onCancel, onConfirm }: Props) {
  const [sessions, setSessions] = useState<number | null>(10);

  const status = useQuery({
    queryKey: keys.embedding,
    queryFn: ({ signal }) => api.embeddingStatus(signal),
    enabled: open,
    staleTime: 0,
    // Only poll while something is actually running — an idle dialog shouldn't
    // wake the server every few seconds.
    refetchInterval: (query) => (query.state.data?.running ? 4000 : false),
  });

  if (!open) return null;

  const data = status.data;
  const running = Boolean(data?.running);
  const pending = data?.pending ?? 0;
  const embedded = data?.embedded ?? 0;
  const total = embedded + pending;
  const percent = total ? Math.round((embedded / total) * 100) : 0;

  return (
    <ConfirmDialog
      open
      title="Make this organization searchable"
      confirmLabel={running ? "Already running" : busy ? "Starting…" : "Start in background"}
      body={
        <>
          {/* The name of this action explains nothing on its own, and this is the
              moment someone is deciding whether to spend hours of CPU on it. So
              lead with what it is for, not with the numbers. */}
          <p>
            Search here works by <b>meaning</b>, not keywords — which is how
            <i> "the load kept dying"</i> finds a message about a connection timing
            out. To do that, every message needs a numeric fingerprint of what it
            says. This is the one-time job that computes them.
          </p>
          <p className="hint">
            A message without one is still in the graph and you can click your way
            to it — but no search will ever surface it.
          </p>

          {status.isLoading && <p className="hint">checking coverage…</p>}

          {data && (
            <>
              <p>
                <b>{embedded.toLocaleString()}</b> of {total.toLocaleString()} messages
                are embedded ({percent}%). Until a message is embedded, semantic
                search cannot match it.
              </p>
              <p className="hint">
                Knowledge items: {data.knowledgeEmbedded} embedded
                {data.knowledgePending > 0 && `, ${data.knowledgePending} waiting`}.
                Fixes, decisions, how-tos and notes are searched alongside your
                transcripts — they are few, so they finish in seconds.
              </p>
            </>
          )}

          {running && (
            <p className="hint">
              A backfill is already running — {pending.toLocaleString()} messages
              to go, about {humanise(pending)} left. This dialog updates as it
              progresses; you can close it and come back.
            </p>
          )}

          {data && !running && pending === 0 && (
            <p className="hint">Everything here is embedded. Nothing to do.</p>
          )}

          {data && !running && pending > 0 && (
            <>
              <label className="dialog__field">
                How much to embed
                <select
                  className="input"
                  value={sessions === null ? "all" : String(sessions)}
                  onChange={(event) =>
                    setSessions(event.target.value === "all" ? null : Number(event.target.value))
                  }
                >
                  <option value="10">the 10 most recent sessions</option>
                  <option value="50">the 50 most recent sessions</option>
                  <option value="all">everything ({pending.toLocaleString()} messages)</option>
                </select>
              </label>
              <p className="hint">
                Newest sessions are embedded first, so search over your recent work
                becomes useful long before the run finishes. Everything is local —
                nothing leaves the machine — but it uses every core while it runs.
                Roughly {humanise(pending)} for all of it. It is resumable: stopping
                and starting again later loses no work.
              </p>
            </>
          )}
        </>
      }
      onCancel={onCancel}
      onConfirm={() => !running && onConfirm(sessions)}
    />
  );
}
