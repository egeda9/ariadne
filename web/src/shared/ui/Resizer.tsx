/**
 * Draggable panel width, persisted per panel.
 *
 * Widths are written to a CSS custom property rather than React state so the
 * drag never re-renders the graph — dragging a divider should not cost a
 * Cytoscape reflow.
 */
import { useCallback, useEffect, useRef } from "react";

type Target = "results" | "detail";

const STORAGE_KEY = (target: Target) => `graphrag.width.${target}`;
const CSS_VAR = (target: Target) => `--${target}-width`;
const MIN = 240;
const MAX = 900;

interface Props {
  target: Target;
  side: "left" | "right";
}

function applyWidth(target: Target, width: number) {
  document.documentElement.style.setProperty(CSS_VAR(target), `${width}px`);
}

export function Resizer({ target, side }: Props) {
  const dragging = useRef(false);

  useEffect(() => {
    const saved = Number(window.localStorage.getItem(STORAGE_KEY(target)));
    if (Number.isFinite(saved) && saved >= MIN) applyWidth(target, saved);
  }, [target]);

  const onMove = useCallback(
    (event: MouseEvent) => {
      if (!dragging.current) return;
      const raw = side === "left" ? event.clientX : window.innerWidth - event.clientX;
      const width = Math.max(MIN, Math.min(MAX, Math.round(raw)));
      applyWidth(target, width);
    },
    [target, side],
  );

  const onUp = useCallback(() => {
    if (!dragging.current) return;
    dragging.current = false;
    document.body.classList.remove("is-resizing");
    const current = document.documentElement.style.getPropertyValue(CSS_VAR(target));
    window.localStorage.setItem(STORAGE_KEY(target), String(parseInt(current, 10)));
    window.dispatchEvent(new Event("resize")); // let the canvas re-measure
  }, [target]);

  useEffect(() => {
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
    return () => {
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
    };
  }, [onMove, onUp]);

  return (
    <div
      className="resizer"
      role="separator"
      aria-orientation="vertical"
      onMouseDown={(event) => {
        event.preventDefault();
        dragging.current = true;
        document.body.classList.add("is-resizing");
      }}
    />
  );
}
