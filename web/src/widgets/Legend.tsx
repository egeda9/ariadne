/**
 * The legend, as a collapsible overlay on the canvas.
 *
 * It used to sit in the header, where ten coloured dots competed with the
 * controls for the eye. It belongs next to the thing it explains, and it's
 * reference material — so it collapses, and remembers that you collapsed it.
 */
import { useEffect, useState } from "react";
import type { Catalog } from "@/entities/graph/catalog";
import { ChevronIcon } from "@/shared/ui/icons";

const STORAGE_KEY = "graphrag.legend.open";

interface Props {
  catalog: Catalog;
}

export function Legend({ catalog }: Props) {
  const [open, setOpen] = useState(
    () => window.localStorage.getItem(STORAGE_KEY) !== "closed",
  );

  useEffect(() => {
    window.localStorage.setItem(STORAGE_KEY, open ? "open" : "closed");
  }, [open]);

  return (
    <div className={`legend ${open ? "legend--open" : ""}`}>
      <button
        type="button"
        className="legend__toggle"
        aria-expanded={open}
        onClick={() => setOpen((was) => !was)}
      >
        {!open && (
          <span className="legend__preview" aria-hidden>
            {catalog.legend.slice(0, 5).map((type) => (
              <span key={type.label} className="legend__dot" style={{ background: type.color }} />
            ))}
          </span>
        )}
        <span>Legend</span>
        <span className={`legend__chevron ${open ? "legend__chevron--up" : ""}`}>
          <ChevronIcon />
        </span>
      </button>

      {open && (
        <ul className="legend__list">
          {catalog.legend.map((type) => (
            <li key={type.label}>
              <span className="legend__dot" style={{ background: type.color }} />
              {type.display}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
