/**
 * The node-type catalog, client side.
 *
 * The server owns this vocabulary (`src/domain/catalog.py`) and ships it over
 * `/api/meta/node-types`. Nothing here hard-codes a label, colour or shape — so
 * declaring a new knowledge type on the server makes it render correctly in the
 * UI with no client change. That is the whole point of the endpoint.
 */
import type { GraphNode, Meta, NodeType } from "@/shared/api/types";

const FALLBACK: NodeType = {
  label: "Node",
  display: "Node",
  color: "#8b93a1",
  shape: "ellipse",
  size: 18,
  rank: 9999,
  isKnowledge: false,
  recategorizable: false,
  editableCategory: false,
  renamable: false,
  renameProp: null,
  bodyProps: [],
};

export class Catalog {
  private readonly byLabel: Map<string, NodeType>;
  readonly types: NodeType[];
  readonly structuralEdges: ReadonlySet<string>;
  readonly categories: readonly string[];

  constructor(meta: Meta) {
    this.types = [...meta.nodeTypes].sort((a, b) => a.rank - b.rank);
    this.byLabel = new Map(this.types.map((t) => [t.label, t]));
    this.structuralEdges = new Set(meta.structuralEdges);
    this.categories = meta.categories;
  }

  get(label: string): NodeType {
    return this.byLabel.get(label) ?? { ...FALLBACK, label, display: label };
  }

  color(label: string): string {
    return this.get(label).color;
  }

  /** Does this type have a category at all? The server decides; we just ask. */
  hasCategory(label: string): boolean {
    return this.get(label).editableCategory;
  }

  /** May a human give this type its own name? Sessions and projects can. */
  isRenamable(label: string): boolean {
    return this.get(label).renamable;
  }

  /** Types worth showing in a legend — knowledge first, then provenance. */
  get legend(): NodeType[] {
    return this.types;
  }

  /** The card snippet: the first non-empty body property this type declares. */
  body(node: GraphNode): string {
    for (const prop of this.get(node.type).bodyProps) {
      const value = node.props[prop];
      if (typeof value === "string" && value.trim()) return value;
      if (Array.isArray(value) && value.length) return value.map(String).join("\n");
    }
    return "";
  }

  /** Edge labels are noise when the relationship is obvious from the layout. */
  showsEdgeLabel(type: string): boolean {
    return !this.structuralEdges.has(type);
  }
}
