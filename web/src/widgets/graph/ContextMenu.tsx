import { useEffect, useRef } from "react";

export interface MenuPosition {
  id: string;
  x: number;
  y: number;
}

interface Props {
  position: MenuPosition;
  onClose: () => void;
  onExpand: () => void;
  onRemove: () => void;
}

export function ContextMenu({ position, onClose, onExpand, onRemove }: Props) {
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const dismiss = (event: Event) => {
      if (!ref.current?.contains(event.target as Node)) onClose();
    };
    const onKey = (event: KeyboardEvent) => event.key === "Escape" && onClose();
    document.addEventListener("mousedown", dismiss);
    document.addEventListener("keydown", onKey);
    document.addEventListener("scroll", onClose, true);
    return () => {
      document.removeEventListener("mousedown", dismiss);
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("scroll", onClose, true);
    };
  }, [onClose]);

  const run = (action: () => void) => () => {
    action();
    onClose();
  };

  return (
    <div
      ref={ref}
      className="context-menu"
      style={{ left: position.x, top: position.y }}
      role="menu"
    >
      <button type="button" role="menuitem" onClick={run(onExpand)}>
        Expand relationships
      </button>
      <button type="button" role="menuitem" onClick={run(onRemove)}>
        Remove from view (with children)
      </button>
    </div>
  );
}
