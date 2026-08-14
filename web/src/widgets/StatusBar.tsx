/** One line of feedback for whatever just happened. */
import { useEffect } from "react";
import { useGraphStore } from "@/store/graphStore";

const DISMISS_AFTER = 8000;

export function StatusBar() {
  const status = useGraphStore((s) => s.status);
  const clearStatus = useGraphStore((s) => s.clearStatus);

  useEffect(() => {
    // Errors stay until the next action; successes fade so they don't mislead.
    if (!status || status.tone === "error") return;
    const timer = window.setTimeout(clearStatus, DISMISS_AFTER);
    return () => window.clearTimeout(timer);
  }, [status, clearStatus]);

  if (!status) return null;

  return (
    <output className={`status status--${status.tone}`} aria-live="polite">
      {status.text}
      <button type="button" className="icon-button" onClick={clearStatus} title="Dismiss">
        ✕
      </button>
    </output>
  );
}
