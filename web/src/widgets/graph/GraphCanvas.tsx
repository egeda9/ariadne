/**
 * The canvas. It renders the store and reports interactions; it holds no state
 * of its own beyond the Cytoscape instance.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import cytoscape from "cytoscape";
import { useShallow } from "zustand/react/shallow";
import type { Catalog } from "@/entities/graph/catalog";
import { useGraphStore } from "@/store/graphStore";
import { ContextMenu, type MenuPosition } from "./ContextMenu";
import { LAYOUTS, buildStylesheet, sync } from "./cytoscapeAdapter";

interface Props {
  catalog: Catalog;
  onExpand: (id: string) => void;
  busyNodeId?: string | null;
  /** Overlays positioned above the canvas — the legend, for instance. */
  children?: React.ReactNode;
}

export function GraphCanvas({ catalog, onExpand, busyNodeId, children }: Props) {
  const container = useRef<HTMLDivElement>(null);
  const cyRef = useRef<cytoscape.Core | null>(null);
  const [menu, setMenu] = useState<MenuPosition | null>(null);
  // Bumped whenever a fresh Cytoscape instance exists. Without it, a remount
  // (or a catalog change) would rebuild an empty canvas that never gets laid
  // out, because `generation` alone hasn't moved — nodes would pile up at the
  // origin at zoom 1.
  const [instance, setInstance] = useState(0);

  const { nodes, edges, generation, layout, selectedId } = useGraphStore(
    useShallow((s) => ({
      nodes: s.nodes,
      edges: s.edges,
      generation: s.generation,
      layout: s.layout,
      selectedId: s.selectedId,
    })),
  );
  const select = useGraphStore((s) => s.select);
  const removeWithDescendants = useGraphStore((s) => s.removeWithDescendants);
  const setStatus = useGraphStore((s) => s.setStatus);

  // ---- instance lifecycle -------------------------------------------------
  useEffect(() => {
    if (!container.current) return;
    const cy = cytoscape({
      container: container.current,
      style: buildStylesheet(catalog),
      layout: { name: "preset" },
    });
    cyRef.current = cy;
    setInstance((n) => n + 1);

    // Cytoscape caches the container's size at construction. Inside a flex
    // layout that size is often 0 on the first paint, and again whenever a side
    // panel opens or a divider is dragged — without this the viewport maths is
    // computed against stale dimensions and the graph lands off-centre.
    const observer = new ResizeObserver(() => cy.resize());
    observer.observe(container.current);

    return () => {
      observer.disconnect();
      cy.destroy();
      cyRef.current = null;
    };
  }, [catalog]);

  // ---- interactions -------------------------------------------------------
  useEffect(() => {
    const cy = cyRef.current;
    if (!cy) return;

    const onTap = (event: cytoscape.EventObject) => select(event.target.id());
    const onDoubleTap = (event: cytoscape.EventObject) => onExpand(event.target.id());
    const onContext = (event: cytoscape.EventObject) => {
      const original = event.originalEvent as MouseEvent | undefined;
      select(event.target.id());
      setMenu({ id: event.target.id(), x: original?.clientX ?? 0, y: original?.clientY ?? 0 });
    };
    const closeMenu = () => setMenu(null);

    cy.on("tap", "node", onTap);
    cy.on("grab", "node", onTap);
    cy.on("dbltap", "node", onDoubleTap);
    cy.on("cxttap", "node", onContext);
    cy.on("tap", closeMenu);

    return () => {
      cy.removeListener("tap", "node", onTap);
      cy.removeListener("grab", "node", onTap);
      cy.removeListener("dbltap", "node", onDoubleTap);
      cy.removeListener("cxttap", "node", onContext);
      cy.removeListener("tap", closeMenu);
    };
  }, [onExpand, select]);

  // ---- model -> canvas ----------------------------------------------------
  // Two effects on purpose: content changes reconcile silently, while
  // `generation` (set when nodes are added or the layout switches) is the
  // explicit signal that a relayout is wanted. Relayouting on every prop change
  // would make the graph jump under the user's cursor.
  useEffect(() => {
    const cy = cyRef.current;
    if (cy) sync(cy, nodes, edges, catalog);
  }, [nodes, edges, catalog]);

  useEffect(() => {
    const cy = cyRef.current;
    if (!cy) return;
    sync(cy, nodes, edges, catalog); // a fresh instance starts empty
    if (cy.nodes().length === 0) return;
    cy.resize(); // the layout fits to the viewport — make sure it knows its size
    // Deliberately not stopped on cleanup: the layout is animated, and any
    // re-render that touches these deps would otherwise abort it mid-flight and
    // strand the nodes wherever the animation had reached.
    cy.layout(LAYOUTS[layout]).run();
    // `nodes`/`edges`/`catalog` are read for the sync above but must not trigger
    // a relayout on their own — that's what `generation` is for.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [generation, layout, instance]);

  // ---- selection + busy highlighting --------------------------------------
  useEffect(() => {
    const cy = cyRef.current;
    if (!cy) return;
    cy.nodes().removeClass("chosen");
    if (selectedId) cy.getElementById(selectedId).addClass("chosen");
  }, [selectedId, nodes]);

  useEffect(() => {
    const cy = cyRef.current;
    if (!cy) return;
    cy.nodes().removeClass("busy");
    if (busyNodeId) cy.getElementById(busyNodeId).addClass("busy");
  }, [busyNodeId]);

  const focus = useCallback((id: string) => {
    const cy = cyRef.current;
    if (!cy) return;
    const element = cy.getElementById(id);
    if (element.nonempty()) cy.animate({ center: { eles: element }, zoom: 1.3 }, { duration: 300 });
  }, []);

  useEffect(() => {
    if (selectedId) focus(selectedId);
  }, [selectedId, focus]);

  return (
    <div className="canvas" onContextMenu={(e) => e.preventDefault()}>
      <div className="canvas__surface" ref={container} />
      {children}
      {menu && (
        <ContextMenu
          position={menu}
          onClose={() => setMenu(null)}
          onExpand={() => onExpand(menu.id)}
          onRemove={() => {
            const removed = removeWithDescendants(menu.id);
            setStatus(`removed ${removed} node(s) from view — the data is untouched`);
          }}
        />
      )}
    </div>
  );
}
