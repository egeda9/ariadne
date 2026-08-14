/**
 * Client state: what is on the canvas, what is selected, what the panels show.
 *
 * Server state (fragments, node detail, category options) belongs to TanStack
 * Query and is deliberately not duplicated here. This store holds only what the
 * *user* has accumulated in the session — which is not derivable from any one
 * request, because exploring is additive: each expansion merges into what came
 * before.
 *
 * The canvas renders from this model rather than being mutated directly, so the
 * graph has a single source of truth that survives remounts and is testable
 * without a DOM.
 */
import { create } from "zustand";
import type { GraphEdge, GraphFragment, GraphNode } from "@/shared/api/types";

export type LayoutMode = "tree" | "force";
export type StatusTone = "info" | "success" | "error";

export interface Status {
  text: string;
  tone: StatusTone;
}

export interface ResultSet {
  title: string;
  ids: string[];
}

const edgeKey = (e: GraphEdge) => `${e.source}__${e.type}__${e.target}`;

interface GraphState {
  nodes: Record<string, GraphNode>;
  edges: Record<string, GraphEdge>;
  /** Bumped whenever nodes are added, so the canvas knows to re-run layout. */
  generation: number;
  selectedId: string | null;
  layout: LayoutMode;
  results: ResultSet | null;
  rows: Record<string, unknown>[];
  status: Status | null;

  merge: (fragment: GraphFragment) => number;
  replace: (fragment: GraphFragment) => void;
  /**
   * Show scalar rows without touching the graph.
   *
   * A query that returns columns rather than nodes has nothing to draw, so it
   * must not wipe the canvas — but its rows still have to reach the panel that
   * renders them. Previously only `replace` stored rows, and `replace` was only
   * called when there were nodes, so every table query silently discarded its
   * own results.
   */
  showRows: (rows: Record<string, unknown>[]) => void;
  upsertNode: (node: GraphNode) => void;
  removeWithDescendants: (id: string) => number;
  clear: () => void;

  select: (id: string | null) => void;
  setLayout: (layout: LayoutMode) => void;
  toggleLayout: () => void;
  showResults: (title: string, nodes: GraphNode[]) => void;
  hideResults: () => void;
  setStatus: (text: string, tone?: StatusTone) => void;
  clearStatus: () => void;
}

export const useGraphStore = create<GraphState>()((set, get) => ({
  nodes: {},
  edges: {},
  generation: 0,
  selectedId: null,
  layout: "tree",
  results: null,
  rows: [],
  status: null,

  merge: (fragment) => {
    let added = 0;
    set((state) => {
      const nodes = { ...state.nodes };
      for (const node of fragment.nodes) {
        if (!nodes[node.id]) added += 1;
        // A later sighting of the same node may carry richer props (a detail
        // fetch after a search hit) — keep the newer one either way.
        nodes[node.id] = { ...nodes[node.id], ...node };
      }
      const edges = { ...state.edges };
      for (const edge of fragment.edges) {
        if (nodes[edge.source] && nodes[edge.target]) edges[edgeKey(edge)] = edge;
      }
      return {
        nodes,
        edges,
        rows: fragment.rows.length ? fragment.rows : state.rows,
        generation: added ? state.generation + 1 : state.generation,
      };
    });
    return added;
  },

  replace: (fragment) => {
    const nodes: Record<string, GraphNode> = {};
    for (const node of fragment.nodes) nodes[node.id] = node;
    const edges: Record<string, GraphEdge> = {};
    for (const edge of fragment.edges) {
      if (nodes[edge.source] && nodes[edge.target]) edges[edgeKey(edge)] = edge;
    }
    set((state) => ({
      nodes,
      edges,
      rows: fragment.rows,
      generation: state.generation + 1,
      selectedId: null,
    }));
  },

  showRows: (rows) =>
    // Deselect: the table shares the right-hand panel with node details, and a
    // node left selected from earlier would hide the rows that just arrived.
    set({ rows, selectedId: null }),

  upsertNode: (node) =>
    set((state) => ({ nodes: { ...state.nodes, [node.id]: { ...state.nodes[node.id], ...node } } })),

  /**
   * Remove a node and everything that hangs below it — the nodes that reach it
   * along directed edges. Mirrors "collapse this branch": messages come off with
   * their session, not the other way round.
   */
  removeWithDescendants: (id) => {
    const { nodes, edges } = get();
    if (!nodes[id]) return 0;

    const incoming = new Map<string, string[]>();
    for (const edge of Object.values(edges)) {
      const list = incoming.get(edge.target);
      if (list) list.push(edge.source);
      else incoming.set(edge.target, [edge.source]);
    }

    const doomed = new Set<string>([id]);
    const queue = [id];
    while (queue.length) {
      const current = queue.pop()!;
      for (const source of incoming.get(current) ?? []) {
        if (!doomed.has(source)) {
          doomed.add(source);
          queue.push(source);
        }
      }
    }

    set((state) => {
      const keptNodes = Object.fromEntries(
        Object.entries(state.nodes).filter(([nodeId]) => !doomed.has(nodeId)),
      );
      const keptEdges = Object.fromEntries(
        Object.entries(state.edges).filter(
          ([, edge]) => !doomed.has(edge.source) && !doomed.has(edge.target),
        ),
      );
      return {
        nodes: keptNodes,
        edges: keptEdges,
        selectedId: state.selectedId && doomed.has(state.selectedId) ? null : state.selectedId,
        results: state.results
          ? { ...state.results, ids: state.results.ids.filter((x) => !doomed.has(x)) }
          : null,
      };
    });
    return doomed.size;
  },

  clear: () =>
    set((state) => ({
      nodes: {},
      edges: {},
      rows: [],
      results: null,
      selectedId: null,
      status: null,
      generation: state.generation + 1,
    })),

  select: (id) => set({ selectedId: id }),
  setLayout: (layout) => set((state) => ({ layout, generation: state.generation + 1 })),
  toggleLayout: () =>
    set((state) => ({
      layout: state.layout === "tree" ? "force" : "tree",
      generation: state.generation + 1,
    })),

  showResults: (title, nodes) =>
    set({
      results: {
        title,
        // Sessions and projects are context, not results — they'd bury the items.
        ids: nodes.filter((n) => n.type !== "Session" && n.type !== "Project").map((n) => n.id),
      },
    }),
  hideResults: () => set({ results: null }),

  setStatus: (text, tone = "info") => set({ status: { text, tone } }),
  clearStatus: () => set({ status: null }),
}));

/** Selector helpers — keep component re-renders narrow. */
export const selectNode = (id: string | null) => (state: GraphState) =>
  id ? (state.nodes[id] ?? null) : null;
