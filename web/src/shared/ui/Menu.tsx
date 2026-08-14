/**
 * An overflow menu.
 *
 * Exists so the destructive and infrequent actions stop competing with the ones
 * people use constantly. Keyboard and screen-reader behaviour is the point of
 * writing it properly: arrow keys move, Escape closes and returns focus, and the
 * trigger reports its expanded state.
 */
import { useEffect, useId, useRef, useState, type ReactNode } from "react";

export interface MenuItem {
  label: string;
  icon?: ReactNode;
  /** One line, always visible under the label. Says *what* the action does. */
  hint?: string;
  /**
   * The longer version, on hover. For actions whose name doesn't explain them —
   * "Embed messages for search" means nothing until someone tells you that
   * search cannot match a message until it has been through this.
   */
  title?: string;
  danger?: boolean;
  onSelect: () => void;
}

interface Props {
  label: string;
  trigger: ReactNode;
  items: MenuItem[];
  align?: "left" | "right";
  disabled?: boolean;
}

export function Menu({ label, trigger, items, align = "right", disabled = false }: Props) {
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const root = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const itemRefs = useRef<(HTMLButtonElement | null)[]>([]);
  const menuId = useId();

  useEffect(() => {
    if (!open) return;
    itemRefs.current[active]?.focus();
  }, [open, active]);

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: MouseEvent) => {
      if (!root.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", onPointerDown);
    return () => document.removeEventListener("mousedown", onPointerDown);
  }, [open]);

  const close = (returnFocus = true) => {
    setOpen(false);
    if (returnFocus) triggerRef.current?.focus();
  };

  const onKeyDown = (event: React.KeyboardEvent) => {
    if (event.key === "Escape") {
      event.stopPropagation();
      close();
    } else if (event.key === "ArrowDown") {
      event.preventDefault();
      setActive((i) => (i + 1) % items.length);
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      setActive((i) => (i - 1 + items.length) % items.length);
    } else if (event.key === "Home") {
      event.preventDefault();
      setActive(0);
    } else if (event.key === "End") {
      event.preventDefault();
      setActive(items.length - 1);
    }
  };

  return (
    <div className="menu" ref={root} onKeyDown={onKeyDown}>
      <button
        ref={triggerRef}
        type="button"
        className={`button button--icon ${open ? "button--on" : ""}`}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? menuId : undefined}
        aria-label={label}
        title={label}
        disabled={disabled}
        onClick={() => {
          setActive(0);
          setOpen((was) => !was);
        }}
      >
        {trigger}
      </button>

      {open && (
        <div className={`menu__list menu__list--${align}`} id={menuId} role="menu" aria-label={label}>
          {items.map((item, index) => (
            <button
              key={item.label}
              ref={(element) => {
                itemRefs.current[index] = element;
              }}
              type="button"
              role="menuitem"
              tabIndex={index === active ? 0 : -1}
              className={`menu__item ${item.danger ? "menu__item--danger" : ""}`}
              title={item.title ?? item.hint}
              onFocus={() => setActive(index)}
              onClick={() => {
                close(false);
                item.onSelect();
              }}
            >
              <span className="menu__icon">{item.icon}</span>
              <span className="menu__text">
                {item.label}
                {item.hint && <small className="menu__hint">{item.hint}</small>}
              </span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
