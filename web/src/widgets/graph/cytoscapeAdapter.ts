/**
 * The Cytoscape adapter — the one module that knows this library exists.
 *
 * Everything above it works with the store's plain `GraphNode` / `GraphEdge`
 * records; this file translates them into elements and keeps the canvas in sync
 * by diffing, never by rebuilding. Swapping the renderer means rewriting this
 * file and nothing else.
 *
 * The stylesheet is *derived from the catalog*, so a node type declared on the
 * server arrives here with its colour, shape and size already correct.
 */
import cytoscape from "cytoscape";
import dagre from "cytoscape-dagre";
import type { Catalog } from "@/entities/graph/catalog";
import type { GraphEdge, GraphNode } from "@/shared/api/types";
import type { LayoutMode } from "@/store/graphStore";

cytoscape.use(dagre);

const NODE_LABEL_LIMIT = 40;
const MESSAGE_LABEL_LIMIT = 20;

export const edgeKey = (e: GraphEdge) => `${e.source}__${e.type}__${e.target}`;

function shortLabel(node: GraphNode): string {
  const limit = node.type === "Message" ? MESSAGE_LABEL_LIMIT : NODE_LABEL_LIMIT;
  const name = node.name ?? "";
  return name.length > limit ? `${name.slice(0, limit - 1)}…` : name;
}

export function buildStylesheet(catalog: Catalog): cytoscape.StylesheetJson {
  const typeStyles = catalog.types.map((type) => ({
    selector: `node[type="${type.label}"]`,
    style: {
      "background-color": type.color,
      shape: type.shape,
      width: type.size,
      height: type.size,
    },
  }));

  return [
    {
      selector: "node",
      style: {
        "background-color": "#8b93a1",
        label: "data(short)",
        // Cytoscape renders to canvas and cannot resolve CSS custom properties —
        // colours here must be literals.
        color: "#e6e9ef",
        "font-size": 10,
        "text-wrap": "ellipsis",
        "text-max-width": 180,
        "text-valign": "bottom",
        "text-halign": "center",
        "text-margin-y": 4,
        "text-background-color": "#14171c",
        "text-background-opacity": 0.82,
        "text-background-padding": 3,
        "text-background-shape": "round-rectangle",
        "text-events": "yes",
        width: 18,
        height: 18,
      },
    },
    ...typeStyles,
    { selector: "node.match", style: { "border-width": 3, "border-color": "#4fd1a5" } },
    { selector: "node.related", style: { "border-width": 2, "border-color": "#6b7280" } },
    { selector: "node.chosen", style: { "border-width": 3, "border-color": "#ffffff" } },
    {
      selector: "node.busy",
      style: { "border-width": 4, "border-color": "#6ea8fe", "border-opacity": 1 },
    },
    {
      selector: "edge",
      style: {
        width: 1,
        "line-color": "#3a414c",
        "target-arrow-color": "#3a414c",
        "target-arrow-shape": "triangle",
        "arrow-scale": 0.8,
        "curve-style": "bezier",
      },
    },
    {
      selector: "edge[?showLabel]",
      style: {
        label: "data(type)",
        "font-size": 8,
        color: "#8b93a1",
        "text-rotation": "autorotate",
        "text-background-color": "#14171c",
        "text-background-opacity": 0.8,
        "text-background-padding": 2,
      },
    },
    {
      selector: 'edge[status="tentative"]',
      style: {
        "line-style": "dashed",
        "line-color": "#c08a3e",
        "target-arrow-color": "#c08a3e",
        color: "#c08a3e",
      },
    },
  ] as unknown as cytoscape.StylesheetJson;
}

// `fit` is the layout's own option rather than a follow-up `cy.fit()` call:
// the layout is the only thing that knows when its positions are final, and
// fitting from the outside races it into a viewport zoomed at the origin.
export const LAYOUTS: Record<LayoutMode, cytoscape.LayoutOptions> = {
  // Hierarchical by default — containment is the graph's dominant structure.
  tree: {
    name: "dagre",
    rankDir: "BT",
    nodeSep: 110,
    rankSep: 95,
    edgeSep: 12,
    animate: true,
    animationDuration: 400,
    fit: true,
    padding: 45,
  } as unknown as cytoscape.LayoutOptions,
  force: {
    name: "cose",
    animate: true,
    animationDuration: 400,
    randomize: false,
    fit: true,
    padding: 45,
    nodeRepulsion: 9000,
    idealEdgeLength: 70,
  } as unknown as cytoscape.LayoutOptions,
};

export function nodeElement(node: GraphNode): cytoscape.ElementDefinition {
  return {
    group: "nodes",
    data: {
      id: node.id,
      type: node.type,
      name: node.name,
      short: shortLabel(node),
      score: node.score ?? null,
      direct: node.direct ?? null,
    },
    classes: node.direct === true ? "match" : node.direct === false ? "related" : "",
  };
}

export function edgeElement(edge: GraphEdge, catalog: Catalog): cytoscape.ElementDefinition {
  return {
    group: "edges",
    data: {
      id: edgeKey(edge),
      source: edge.source,
      target: edge.target,
      type: edge.type,
      status: edge.status ?? null,
      showLabel: catalog.showsEdgeLabel(edge.type),
    },
  };
}

/**
 * Reconcile the canvas with the model: add what is new, drop what is gone,
 * update what changed. Returns true if anything was added (the caller re-runs
 * layout only then — relayouting on every selection would be nauseating).
 */
export function sync(
  cy: cytoscape.Core,
  nodes: Record<string, GraphNode>,
  edges: Record<string, GraphEdge>,
  catalog: Catalog,
): boolean {
  let added = false;

  cy.batch(() => {
    for (const element of cy.nodes()) {
      const node = nodes[element.id()];
      if (!node) {
        element.remove();
        continue;
      }
      if (element.data("type") !== node.type || element.data("name") !== node.name) {
        element.data({ type: node.type, name: node.name, short: shortLabel(node) });
      }
    }
    for (const element of cy.edges()) {
      if (!edges[element.id()]) element.remove();
    }
    for (const node of Object.values(nodes)) {
      if (cy.getElementById(node.id).empty()) {
        cy.add(nodeElement(node));
        added = true;
      }
    }
    for (const edge of Object.values(edges)) {
      if (cy.getElementById(edgeKey(edge)).empty()) cy.add(edgeElement(edge, catalog));
    }
  });

  return added;
}
