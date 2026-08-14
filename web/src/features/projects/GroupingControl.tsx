/**
 * A project's directories, and the two ways to overrule how they were grouped.
 *
 * Projects group by name at ingest, which is a guess: two directories called
 * `api` are probably not one project, and one project moved to a new disk is
 * not two. So each directory can be split out on its own, and the whole project
 * can be folded into another one. Both are stored server-side as pins, so they
 * survive the next re-ingest — nothing here has to be redone after a backfill.
 */
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError } from "@/shared/api/client";
import { api, keys } from "@/shared/api/endpoints";
import type { GraphNode } from "@/shared/api/types";
import { useGraphStore } from "@/store/graphStore";

interface Props {
  node: GraphNode;
}

export function GroupingControl({ node }: Props) {
  const client = useQueryClient();
  const upsertNode = useGraphStore((s) => s.upsertNode);
  const removeWithDescendants = useGraphStore((s) => s.removeWithDescendants);
  const select = useGraphStore((s) => s.select);
  const setStatus = useGraphStore((s) => s.setStatus);

  const [target, setTarget] = useState("");
  const [error, setError] = useState<string | null>(null);

  const paths = Array.isArray(node.props.paths) ? (node.props.paths as string[]) : [];
  const pinned = new Set(
    Array.isArray(node.props.pinned) ? (node.props.pinned as string[]) : [],
  );

  // The other projects, for "group into". The seed query is already the list of
  // projects, so this needs no endpoint of its own.
  const projects = useQuery({
    queryKey: keys.seed,
    queryFn: ({ signal }) => api.seed(signal),
  });
  const others = (projects.data?.nodes ?? []).filter(
    (p) => p.type === "Project" && p.id !== node.id,
  );

  const refresh = () => {
    void client.invalidateQueries({ queryKey: keys.seed });
    void client.invalidateQueries({ queryKey: keys.node(node.id) });
  };

  const group = useMutation({
    mutationFn: (targetId: string) => api.groupProjects(node.id, targetId),
    onSuccess: (result) => {
      // This project is gone: its sessions now hang off the target.
      removeWithDescendants(node.id);
      upsertNode(result.project);
      select(result.project.id);
      refresh();
      setStatus(
        `grouped “${result.absorbed}” into “${result.project.name}” — ` +
          `${result.sessionsMoved} session(s) moved`,
        "success",
      );
    },
    onError: (cause) => setError(cause instanceof ApiError ? cause.message : String(cause)),
  });

  const ungroup = useMutation({
    mutationFn: (path: string) => api.ungroupProject(node.id, path),
    onSuccess: (result) => {
      upsertNode(result.remaining);
      upsertNode(result.project);
      refresh();
      setStatus(
        `“${result.path}” is now its own project, “${result.project.name}” — ` +
          `${result.sessionsMoved} session(s) moved`,
        "success",
      );
    },
    onError: (cause) => setError(cause instanceof ApiError ? cause.message : String(cause)),
  });

  const busy = group.isPending || ungroup.isPending;

  return (
    <div className="field grouping">
      <span className="field__label">
        directories{paths.length > 1 ? ` (${paths.length})` : ""}
      </span>
      <ul className="grouping__paths">
        {paths.map((path) => (
          <li key={path}>
            <code>{path}</code>
            {pinned.has(path) && (
              <span className="rename__badge" title="Assigned to this project by hand">
                pinned
              </span>
            )}
            {paths.length > 1 && (
              <button
                type="button"
                className="link-button"
                disabled={busy}
                title="Give this directory a project of its own"
                onClick={() => {
                  setError(null);
                  ungroup.mutate(path);
                }}
              >
                split out
              </button>
            )}
          </li>
        ))}
      </ul>

      {others.length > 0 && (
        <div className="grouping__merge">
          <label className="field__label" htmlFor="group-into">
            group into
          </label>
          <select
            id="group-into"
            className="input"
            value={target}
            disabled={busy}
            onChange={(event) => setTarget(event.target.value)}
          >
            <option value="">another project…</option>
            {others.map((other) => (
              <option key={other.id} value={other.id}>
                {other.fullName || other.name}
              </option>
            ))}
          </select>
          <button
            type="button"
            className="button button--small"
            disabled={busy || !target}
            onClick={() => {
              setError(null);
              group.mutate(target);
            }}
          >
            Group
          </button>
          <span className="hint">
            This project disappears; its directories and sessions move.
          </span>
        </div>
      )}

      {error && <span className="hint hint--error">{error}</span>}
    </div>
  );
}
