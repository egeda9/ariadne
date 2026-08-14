/**
 * Renaming a node — a session or a project — in place.
 *
 * The title is the heading until you click Rename, then it's an input. Enter
 * saves, Escape cancels — nothing is committed by merely clicking away, because
 * a title you half-typed is not a title you meant.
 *
 * Whether a node can be renamed at all comes from the catalog, so this component
 * never checks a label.
 *
 * Everything here uses `fullName`, never `name`: `name` is shortened for the
 * canvas, and seeding the input with it would save the trailing "…" as the
 * node's real name the moment you pressed Enter.
 */
import { useEffect, useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ApiError } from "@/shared/api/client";
import { api, keys } from "@/shared/api/endpoints";
import type { GraphNode } from "@/shared/api/types";
import { useGraphStore } from "@/store/graphStore";

interface Props {
  node: GraphNode;
  /** The property holding the override, so we can show "reset to original". */
  overrideProp?: string;
}

export function RenameControl({ node, overrideProp = "displayTitle" }: Props) {
  const client = useQueryClient();
  const upsertNode = useGraphStore((s) => s.upsertNode);
  const setStatus = useGraphStore((s) => s.setStatus);

  const fullName = node.fullName || node.name;
  const override = node.props[overrideProp];
  const renamed = typeof override === "string" && override.length > 0;

  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState("");
  const [error, setError] = useState<string | null>(null);
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => {
    setEditing(false);
    setError(null);
  }, [node.id]);

  useEffect(() => {
    if (editing) input.current?.select();
  }, [editing]);

  const save = useMutation({
    mutationFn: (title: string | null) => api.rename(node.id, title),
    onSuccess: (result) => {
      upsertNode(result.node);
      client.setQueryData(keys.node(node.id), result.node);
      void client.invalidateQueries({ queryKey: keys.seed });
      setEditing(false);
      setStatus(
        result.cleared
          ? `name reset to “${result.node.fullName || result.node.name}”`
          : `renamed to “${result.current}”`,
        "success",
      );
    },
    onError: (cause) => setError(cause instanceof ApiError ? cause.message : String(cause)),
  });

  if (!editing) {
    return (
      <div className="rename">
        <h2 className="panel__title">{fullName}</h2>
        <div className="rename__actions">
          <button
            type="button"
            className="link-button"
            onClick={() => {
              setError(null);
              setDraft(renamed ? String(override) : fullName);
              setEditing(true);
            }}
          >
            Rename
          </button>
          {renamed && (
            <>
              <span className="rename__badge" title="This name was set by hand">
                renamed
              </span>
              <button
                type="button"
                className="link-button"
                disabled={save.isPending}
                onClick={() => save.mutate(null)}
              >
                reset
              </button>
            </>
          )}
        </div>
      </div>
    );
  }

  const commit = () => {
    const value = draft.trim();
    setError(null);
    save.mutate(value ? value : null);
  };

  return (
    <div className="rename">
      <input
        ref={input}
        className="input rename__input"
        value={draft}
        maxLength={120}
        autoFocus
        aria-label="Name"
        disabled={save.isPending}
        onChange={(event) => setDraft(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === "Enter") commit();
          if (event.key === "Escape") {
            event.stopPropagation();
            setEditing(false);
          }
        }}
      />
      <div className="rename__actions">
        <button
          type="button"
          className="button button--primary button--small"
          disabled={save.isPending}
          onClick={commit}
        >
          Save
        </button>
        <button
          type="button"
          className="button button--small"
          disabled={save.isPending}
          onClick={() => setEditing(false)}
        >
          Cancel
        </button>
        <span className="hint">Empty to restore the original name</span>
      </div>
      {error && <span className="hint hint--error">{error}</span>}
    </div>
  );
}
