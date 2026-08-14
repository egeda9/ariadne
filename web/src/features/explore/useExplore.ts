/**
 * The exploration use cases, as one hook.
 *
 * Components call `explore.expand(id)`; they don't know about endpoints, the
 * store, or how a fragment merges. Each action owns its own status reporting so
 * the feedback is consistent no matter which control triggered it.
 */
import { useCallback, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api } from "@/shared/api/endpoints";
import { ApiError } from "@/shared/api/client";
import { useGraphStore } from "@/store/graphStore";

export function useExplore() {
  const client = useQueryClient();
  const merge = useGraphStore((s) => s.merge);
  const replace = useGraphStore((s) => s.replace);
  const showResults = useGraphStore((s) => s.showResults);
  const showRows = useGraphStore((s) => s.showRows);
  const setStatus = useGraphStore((s) => s.setStatus);
  const setLayout = useGraphStore((s) => s.setLayout);

  const [busyNodeId, setBusyNodeId] = useState<string | null>(null);
  const [pending, setPending] = useState(0);

  const guard = useCallback(
    async <T,>(action: () => Promise<T>, whileRunning: string): Promise<T | null> => {
      setPending((n) => n + 1);
      setStatus(whileRunning);
      try {
        return await action();
      } catch (error) {
        setStatus(error instanceof ApiError ? error.message : String(error), "error");
        return null;
      } finally {
        setPending((n) => Math.max(0, n - 1));
      }
    },
    [setStatus],
  );

  const loadProjects = useCallback(
    () =>
      guard(async () => {
        const fragment = await client.fetchQuery({
          queryKey: ["seed"],
          queryFn: ({ signal }) => api.seed(signal),
        });
        merge(fragment);
        setStatus(`${fragment.nodes.length} projects`, "success");
      }, "loading projects…"),
    [client, guard, merge, setStatus],
  );

  const loadKnowledge = useCallback(
    () =>
      guard(async () => {
        const fragment = await client.fetchQuery({
          queryKey: ["knowledge"],
          queryFn: ({ signal }) => api.knowledge(signal),
        });
        if (!fragment.nodes.length) {
          // Empty knowledge is an offer, not an error: returning false lets the
          // caller open the extraction dialog, which can say what a run would
          // cover and what it costs. Telling people to go and run a script was
          // the old answer, and it left the app with nothing to do about it.
          setStatus("no knowledge captured for this organization yet", "info");
          return false;
        }
        merge(fragment);
        showResults("Knowledge", fragment.nodes);
        setStatus(
          `${fragment.nodes.length} items, ${fragment.edges.length} relationships (dashed = tentative)`,
          "success",
        );
        return true;
      }, "loading knowledge…"),
    [client, guard, merge, setStatus, showResults],
  );

  const expand = useCallback(
    (id: string) =>
      guard(async () => {
        setBusyNodeId(id);
        try {
          const fragment = await api.expand(id);
          const added = merge(fragment);
          setStatus(added ? `+${added} nodes` : "no new neighbours", added ? "success" : "info");
        } finally {
          setBusyNodeId(null);
        }
      }, "expanding…"),
    [guard, merge, setStatus],
  );

  const search = useCallback(
    (text: string) =>
      guard(async () => {
        let fragment;
        try {
          fragment = await api.search(text);
        } catch (error) {
          // An org with no vectors at all is the one search failure with a fix
          // the UI can offer, so it comes back as `false` for the caller to act
          // on rather than as an error the user can only read.
          if (error instanceof ApiError && error.kind === "NotEmbeddedError") {
            setStatus(error.message, "info");
            return false;
          }
          throw error;
        }
        if (!fragment.nodes.length) {
          // The likeliest cause of an empty semantic search is too *short* a
          // query, which is the opposite of the keyword-search instinct. Say so
          // here, where someone has just been surprised by it.
          setStatus(
            "no results — try describing it more fully; a sentence works better than a keyword",
            "info",
          );
          return null;
        }
        // A search is a fresh, focused view rather than another layer on the pile.
        replace(fragment);
        setLayout("tree");
        showResults(`Search: ${text}`, fragment.nodes);
        const direct = fragment.nodes.filter((n) => n.direct === true).length;
        const related = fragment.nodes.filter((n) => n.direct === false).length;
        setStatus(
          `${direct} text match${direct === 1 ? "" : "es"} · ${related} related`,
          "success",
        );
        return true;
      }, "searching…"),
    [guard, replace, setLayout, setStatus, showResults],
  );

  const runCypher = useCallback(
    (text: string) =>
      guard(async () => {
        const fragment = await api.cypher(text);
        if (fragment.nodes.length) {
          replace(fragment);
          setLayout("tree");
          showResults("Cypher", fragment.nodes);
        } else if (fragment.rows.length) {
          // Columns, not nodes: nothing to draw, but the rows are the answer.
          showRows(fragment.rows);
        }
        if (!fragment.nodes.length && !fragment.rows.length) {
          // Node results are filtered to the active organization *after* the
          // query runs, so a query that hard-codes a different org id returns
          // absolutely nothing — no error, no rows, no hint as to why. Say it,
          // because the query itself looks perfectly correct.
          setStatus(
            "no results — note that node results are limited to the active organization",
            "info",
          );
          return fragment;
        }
        const parts = [];
        if (fragment.nodes.length) parts.push(`${fragment.nodes.length} nodes`);
        if (fragment.edges.length) parts.push(`${fragment.edges.length} edges`);
        // Say where the table went. It renders in the right-hand panel, which is
        // not where someone who just typed a query is looking.
        if (fragment.rows.length) parts.push(`${fragment.rows.length} rows → right panel`);
        setStatus(parts.join(" · "), "success");
        return fragment;
      }, "running query…"),
    [guard, replace, setLayout, setStatus, showResults, showRows],
  );

  return { loadProjects, loadKnowledge, expand, search, runCypher, busyNodeId, busy: pending > 0 };
}
