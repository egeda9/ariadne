/**
 * A confirmation dialog for destructive actions.
 *
 * Replaces `window.confirm` + `window.prompt`: focus-trapped, escapable, and
 * able to say what will actually happen. Requiring the phrase to be typed is
 * the point — a reflexive "OK" click shouldn't be able to wipe a database.
 */
import { useEffect, useId, useRef, useState } from "react";

interface Props {
  open: boolean;
  title: string;
  body: React.ReactNode;
  confirmPhrase?: string;
  confirmLabel?: string;
  danger?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}

export function ConfirmDialog({
  open,
  title,
  body,
  confirmPhrase,
  confirmLabel = "Confirm",
  danger = false,
  onConfirm,
  onCancel,
}: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [typed, setTyped] = useState("");
  const inputId = useId();

  useEffect(() => {
    const element = dialog.current;
    if (!element) return;
    if (open && !element.open) {
      setTyped("");
      element.showModal();
    } else if (!open && element.open) {
      element.close();
    }
  }, [open]);

  const ready = !confirmPhrase || typed === confirmPhrase;

  return (
    <dialog className="dialog" ref={dialog} onCancel={onCancel} onClose={onCancel}>
      <h2 className="dialog__title">{title}</h2>
      <div className="dialog__body">{body}</div>
      {confirmPhrase && (
        <label className="dialog__field" htmlFor={inputId}>
          Type <code>{confirmPhrase}</code> to continue
          <input
            id={inputId}
            className="input"
            value={typed}
            autoComplete="off"
            onChange={(event) => setTyped(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter" && ready) onConfirm();
            }}
          />
        </label>
      )}
      <div className="dialog__actions">
        <button type="button" className="button" onClick={onCancel}>
          Cancel
        </button>
        <button
          type="button"
          className={`button ${danger ? "button--danger" : "button--primary"}`}
          disabled={!ready}
          onClick={onConfirm}
        >
          {confirmLabel}
        </button>
      </div>
    </dialog>
  );
}
