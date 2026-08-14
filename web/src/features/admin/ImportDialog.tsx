/**
 * Loading transcripts — the everyday action, distinct from Reset.
 *
 * Reset exists to rebuild from scratch and destroys hand-made edits. Importing
 * only adds: every write is a MERGE on a stable key, so it picks up new
 * sessions and leaves everything else alone. Burying the source picker inside
 * the destructive dialog made the safe operation the hard one to find.
 */
import { useState } from "react";
import { ConfirmDialog } from "@/shared/ui/ConfirmDialog";
import { SourcePicker } from "./SourcePicker";

interface Props {
  open: boolean;
  busy: boolean;
  onCancel: () => void;
  onConfirm: (sources: string[]) => void;
}

export function ImportDialog({ open, busy, onCancel, onConfirm }: Props) {
  const [sources, setSources] = useState<string[]>([]);

  if (!open) return null;

  return (
    <ConfirmDialog
      open
      title="Load transcripts"
      confirmLabel={busy ? "Loading…" : "Load"}
      body={
        <>
          <SourcePicker selected={sources} onChange={setSources} />
          <p>
            Adds sessions and messages to this organization. Nothing is deleted,
            and re-running is safe — existing sessions are updated in place
            rather than duplicated.
          </p>
          <p className="hint">
            Embeddings are not rebuilt here; run <code>python embed_backfill.py</code>{" "}
            afterwards to make new messages searchable.
          </p>
        </>
      }
      onCancel={onCancel}
      onConfirm={() => onConfirm(sources)}
    />
  );
}
