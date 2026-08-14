/**
 * Write-side operations that change the graph as a whole.
 *
 * Reset is destructive and irreversible, so it demands a typed confirmation and
 * says exactly what it will do first — the guard belongs in front of the user,
 * and the server enforces its own token regardless of what this client does.
 */
import { useCallback } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ApiError } from "@/shared/api/client";
import { api, keys } from "@/shared/api/endpoints";
import { useGraphStore } from "@/store/graphStore";

export const RESET_TOKEN = "RESET";

export function useAdmin() {
  const client = useQueryClient();
  const setStatus = useGraphStore((s) => s.setStatus);
  const clear = useGraphStore((s) => s.clear);

  const report = useCallback(
    (error: unknown) => setStatus(error instanceof ApiError ? error.message : String(error), "error"),
    [setStatus],
  );

  const invalidateGraph = useCallback(() => {
    void client.invalidateQueries({ queryKey: keys.knowledge });
    void client.invalidateQueries({ queryKey: keys.seed });
    void client.invalidateQueries({ queryKey: keys.categoryVocabulary });
    void client.invalidateQueries({ queryKey: keys.customizations });
  }, [client]);

  const reloadKnowledge = useMutation({
    mutationFn: () => api.reloadKnowledge(),
    onMutate: () => setStatus("reloading curated documents…"),
    onSuccess: (result) => {
      invalidateGraph();
      // Name the folder. The set is per-organization, so "nothing to load" is
      // only actionable if you can see which directory was empty — that
      // ambiguity is what made a shared folder feel like a data leak.
      if (!result.files) {
        setStatus(
          `no curated documents for this organization — ${result.location}/ is empty or absent`,
          "info",
        );
        return;
      }
      const summary = Object.entries(result.counts)
        .filter(([, count]) => count > 0)
        .map(([kind, count]) => `${count} ${kind}`)
        .join(", ");
      setStatus(
        `reloaded ${result.files} document(s) from ${result.location} — ${summary || "nothing"}`,
        "success",
      );
    },
    onError: report,
  });

  const uploadMarkdown = useMutation({
    mutationFn: async (file: File) => api.loadMarkdown(file.name, await file.text()),
    onMutate: (file: File) => setStatus(`loading ${file.name}…`),
    onSuccess: (result) => {
      invalidateGraph();
      setStatus(`loaded note: ${result.title}`, "success");
    },
    onError: report,
  });

  const summarise = (sources: { agent: string; sessions: number; unparsedLines: number; error?: string | null }[]) =>
    sources
      .map((s) =>
        s.error
          ? `${s.agent}: failed (${s.error})`
          : `${s.agent}: ${s.sessions} sessions` +
            (s.unparsedLines ? `, ${s.unparsedLines} unreadable lines` : ""),
      )
      .join(" · ");

  const importTranscripts = useMutation({
    mutationFn: (sources: string[] = []) => api.importTranscripts(sources),
    onMutate: () => setStatus("loading transcripts…"),
    onSuccess: (result) => {
      invalidateGraph();
      const detail = summarise(result.sources ?? []);
      setStatus(
        `imported ${result.provenance.sessions ?? 0} sessions, ` +
          `${result.provenance.messages ?? 0} messages` + (detail ? ` (${detail})` : ""),
        "success",
      );
    },
    onError: report,
  });

  const extract = useMutation({
    mutationFn: (limit: number | null) => api.extract(limit),
    onMutate: (limit) =>
      setStatus(
        `extracting knowledge from ${limit ?? "all"} sessions — one Claude call each, this takes a while…`,
      ),
    onSuccess: (result) => {
      invalidateGraph();
      void client.invalidateQueries({ queryKey: keys.extraction });
      const summary = Object.entries(result.knowledge.counts)
        .filter(([, count]) => count > 0)
        .map(([kind, count]) => `${count} ${kind}`)
        .join(", ");
      // "0 items" reads as a failure; say that the sessions were read and had
      // nothing durable in them, which is a normal and useful outcome.
      setStatus(
        summary
          ? `extracted from ${result.sessions.length} sessions — ${summary}`
          : `read ${result.sessions.length} sessions — nothing durable to keep`,
        "success",
      );
    },
    onError: report,
  });

  const startEmbedding = useMutation({
    mutationFn: (sessions: number | null) => api.startEmbedding(sessions),
    onMutate: () => setStatus("starting the embedding backfill…"),
    onSuccess: (result) => {
      void client.invalidateQueries({ queryKey: keys.embedding });
      if (result.status === "already running") {
        setStatus(`a backfill is already running — ${result.pending} messages to go`, "info");
        return;
      }
      setStatus(
        `embedding started in background — ${result.pending} messages to go. ` +
          "Newest sessions first; search improves as it runs.",
        "success",
      );
    },
    onError: report,
  });

  const reset = useMutation({
    mutationFn: (sources: string[] = []) => api.reset(RESET_TOKEN, sources),
    onMutate: () => setStatus("resetting — wiping and rebuilding, this takes a moment…"),
    onSuccess: (result) => {
      clear();
      void client.invalidateQueries();
      // Name the sources: "0 sessions" is a very different message when it
      // says which reader produced nothing.
      const perSource = summarise(result.sources ?? []);
      setStatus(
        `reset done — ${result.provenance.sessions ?? 0} sessions, ` +
          `${result.provenance.messages ?? 0} messages` +
          (perSource ? ` (${perSource})` : "") +
          `; embeddings ${result.embedding}`,
        "success",
      );
    },
    onError: report,
  });

  return {
    reloadKnowledge, uploadMarkdown, importTranscripts,
    extract, startEmbedding, reset,
  };
}
