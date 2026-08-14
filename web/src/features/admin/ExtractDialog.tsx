/**
 * Offering extraction from the empty Knowledge view.
 *
 * This is the only action in the app that leaves the machine and costs money —
 * one Claude call per session — so it is offered rather than performed. Opening
 * Knowledge asks the server what a run would cover; nothing is spent until the
 * button is pressed, and the count you are about to pay for is on the button.
 */
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, keys } from "@/shared/api/endpoints";
import { ConfirmDialog } from "@/shared/ui/ConfirmDialog";

/** Enough to judge quality on your own transcripts before committing to the rest. */
const DEFAULT_LIMIT = 10;

interface Props {
  open: boolean;
  busy: boolean;
  onCancel: () => void;
  onConfirm: (limit: number | null) => void;
}

export function ExtractDialog({ open, busy, onCancel, onConfirm }: Props) {
  const [limit, setLimit] = useState<number | null>(DEFAULT_LIMIT);

  const status = useQuery({
    queryKey: keys.extraction,
    queryFn: ({ signal }) => api.extractionStatus(signal),
    enabled: open,
    staleTime: 0,
  });

  if (!open) return null;

  const data = status.data;
  const pending = data?.pending ?? 0;
  const runnable = Boolean(data?.available) && pending > 0;
  const count = limit === null ? pending : Math.min(limit, pending);

  return (
    <ConfirmDialog
      open
      title="No knowledge here yet"
      confirmLabel={busy ? "Extracting…" : `Extract ${count || ""} ${count === 1 ? "session" : "sessions"}`.trim()}
      body={
        <>
          <p>
            Knowledge is distilled from sessions by Claude — the fixes, decisions
            and how-tos worth keeping. Nothing has been extracted for this
            organization yet.
          </p>

          {status.isLoading && <p className="hint">checking what there is to extract…</p>}

          {data && !data.available && (
            <>
              <p className="hint">{data.reason}</p>
              <p className="hint">
                Only this step needs a key. Knowledge can also be filled without
                one, and without leaving the machine — <b>Reload knowledge base</b>{" "}
                re-applies every <code>examples/*.json</code>, and <b>Load a .md
                file</b> turns notes into knowledge. Both are in the header menu.
                What a key buys you is knowledge distilled from your own sessions.
              </p>
            </>
          )}

          {data && data.available && pending === 0 && (
            <p className="hint">
              Every session here has already been through extraction — it simply
              found nothing durable to keep.
            </p>
          )}

          {data && data.available && pending > 0 && (
            <>
              <label className="dialog__field">
                How many sessions
                <select
                  className="input"
                  value={limit === null ? "all" : String(limit)}
                  onChange={(event) =>
                    setLimit(event.target.value === "all" ? null : Number(event.target.value))
                  }
                >
                  <option value="10">10 — a trial pass</option>
                  <option value="50">50</option>
                  <option value="all">all {pending}</option>
                </select>
              </label>
              <p className="hint">
                {pending} of {data.sessions} sessions have nothing extracted from them
                yet. This calls <code>{data.model}</code> once per session and is the
                only step that leaves your machine. Start small — you can run it
                again for the rest once you like what it keeps.
              </p>
            </>
          )}
        </>
      }
      onCancel={onCancel}
      onConfirm={() => runnable && onConfirm(limit)}
    />
  );
}
