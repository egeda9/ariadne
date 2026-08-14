/**
 * The shell: fetch the catalog once, then compose the widgets.
 *
 * Nothing renders until the catalog is available, because every colour, label
 * and shape below comes from it — that's the deal that keeps the client free of
 * hard-coded node types.
 */
import { useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Catalog } from "@/entities/graph/catalog";
import { CypherBar } from "@/features/cypher/CypherBar";
import { RESET_TOKEN, useAdmin } from "@/features/admin/useAdmin";
import { ResetWarning } from "@/features/admin/ResetWarning";
import { ImportDialog } from "@/features/admin/ImportDialog";
import { ExtractDialog } from "@/features/admin/ExtractDialog";
import { EmbedDialog } from "@/features/admin/EmbedDialog";
import { useExplore } from "@/features/explore/useExplore";
import { api, keys } from "@/shared/api/endpoints";
import { ConfirmDialog } from "@/shared/ui/ConfirmDialog";
import { Resizer } from "@/shared/ui/Resizer";
import { useGraphStore } from "@/store/graphStore";
import { useOrgStore } from "@/store/orgStore";
import { GraphCanvas } from "@/widgets/graph/GraphCanvas";
import { Header } from "@/widgets/Header";
import { Legend } from "@/widgets/Legend";
import { DetailPanel } from "@/widgets/panels/DetailPanel";
import { ResultsPanel } from "@/widgets/panels/ResultsPanel";
import { StatusBar } from "@/widgets/StatusBar";

export function App() {
  const meta = useQuery({
    queryKey: keys.meta,
    queryFn: ({ signal }) => api.meta(signal),
    staleTime: Infinity,
  });

  const catalog = useMemo(() => (meta.data ? new Catalog(meta.data) : null), [meta.data]);

  const explore = useExplore();
  const admin = useAdmin();
  const results = useGraphStore((s) => s.results);
  const [cypherOpen, setCypherOpen] = useState(false);
  const [resetOpen, setResetOpen] = useState(false);
  const [resetSources, setResetSources] = useState<string[]>([]);
  const [importOpen, setImportOpen] = useState(false);
  const [extractOpen, setExtractOpen] = useState(false);
  const [embedOpen, setEmbedOpen] = useState(false);
  const [searchTerm, setSearchTerm] = useState("");

  const activeOrg = useOrgStore((s) => s.activeId);

  // Load the entry points once an organization is chosen — and again when the
  // choice changes, because the previous org's graph was cleared.
  useEffect(() => {
    if (catalog && activeOrg) void explore.loadProjects();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [catalog, activeOrg]);

  if (meta.isLoading) {
    return <main className="boot">Loading the node catalog…</main>;
  }

  if (meta.isError || !catalog) {
    return (
      <main className="boot boot--error">
        <h1>Can&apos;t reach the API</h1>
        <p>{(meta.error as Error)?.message}</p>
        <p className="hint">
          Start the stack with <code>./start.sh</code>, then reload.
        </p>
      </main>
    );
  }

  return (
    <div className="shell">
      <Header
        busy={explore.busy}
        cypherOpen={cypherOpen}
        onSearch={(text) => {
          setSearchTerm(text);
          // `false` means the org has no vectors at all — every query would
          // come back empty, so offer to fix that rather than just say so.
          void explore.search(text).then((ok) => {
            if (ok === false) setEmbedOpen(true);
          });
        }}
        onLoadProjects={() => void explore.loadProjects()}
        onLoadKnowledge={() => {
          setSearchTerm("");
          // `false` means the view is empty (`null` means the load failed) —
          // offer to fill it rather than leaving a dead end.
          void explore.loadKnowledge().then((found) => {
            if (found === false) setExtractOpen(true);
          });
        }}
        onToggleCypher={() => setCypherOpen((open) => !open)}
        onUploadMarkdown={(file) => admin.uploadMarkdown.mutate(file)}
        onImport={() => setImportOpen(true)}
        onReloadKnowledge={() => admin.reloadKnowledge.mutate()}
        onEmbed={() => setEmbedOpen(true)}
        onReset={() => {
          setResetSources([]);
          setResetOpen(true);
        }}
      />

      <CypherBar
        open={cypherOpen}
        busy={explore.busy}
        onRun={(query) => {
          setSearchTerm("");
          void explore.runCypher(query);
        }}
      />

      <main className="workspace">
        {!activeOrg && (
          <div className="curtain">
            <h2>Pick an organization</h2>
            <p className="hint">
              Every view and every load is relative to one organization. Choose one
              in the header — or create your first.
            </p>
            <p className="hint">
              To fill it: <code>python backfill.py --org &lt;id&gt;</code>
            </p>
          </div>
        )}
        {results && (
          <>
            <ResultsPanel catalog={catalog} highlight={searchTerm} />
            <Resizer target="results" side="left" />
          </>
        )}
        <GraphCanvas
          catalog={catalog}
          onExpand={(id) => void explore.expand(id)}
          busyNodeId={explore.busyNodeId}
        >
          <Legend catalog={catalog} />
        </GraphCanvas>
        <Resizer target="detail" side="right" />
        <DetailPanel catalog={catalog} />
      </main>

      <StatusBar />

      <ImportDialog
        open={importOpen}
        busy={admin.importTranscripts.isPending}
        onCancel={() => setImportOpen(false)}
        onConfirm={(sources) => {
          setImportOpen(false);
          admin.importTranscripts.mutate(sources);
        }}
      />

      <EmbedDialog
        open={embedOpen}
        busy={admin.startEmbedding.isPending}
        onCancel={() => setEmbedOpen(false)}
        onConfirm={(sessions) => {
          setEmbedOpen(false);
          admin.startEmbedding.mutate(sessions);
        }}
      />

      <ExtractDialog
        open={extractOpen}
        busy={admin.extract.isPending}
        onCancel={() => setExtractOpen(false)}
        onConfirm={(limit) => {
          setExtractOpen(false);
          admin.extract.mutate(limit, {
            onSuccess: () => void explore.loadKnowledge(),
          });
        }}
      />

      <ConfirmDialog
        open={resetOpen}
        danger
        title="Wipe and rebuild this organization?"
        confirmPhrase={RESET_TOKEN}
        confirmLabel="Wipe and rebuild"
        body={<ResetWarning sources={resetSources} onSourcesChange={setResetSources} />}
        onCancel={() => setResetOpen(false)}
        onConfirm={() => {
          setResetOpen(false);
          admin.reset.mutate(resetSources);
        }}
      />
    </div>
  );
}
