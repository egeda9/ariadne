/** The read-only query bar. */
import { useRef, useState } from "react";
import { CYPHER_TEMPLATES } from "./templates";

interface Props {
  open: boolean;
  onRun: (query: string) => void;
  busy: boolean;
}

export function CypherBar({ open, onRun, busy }: Props) {
  const [text, setText] = useState("");
  const input = useRef<HTMLTextAreaElement>(null);

  if (!open) return null;

  const run = () => {
    const query = text.trim();
    if (query) onRun(query);
  };

  return (
    <section className="cypher" aria-label="Cypher query">
      <div className="cypher__row">
        <select
          className="select select--small"
          value=""
          onChange={(event) => {
            const template = CYPHER_TEMPLATES[Number(event.target.value)];
            if (template) {
              // Verbatim. Templates scope themselves with `$org`, which the
              // server binds to the active organization — so no tenant id is
              // baked into the text, and a template stays correct when you
              // switch organizations instead of silently querying the old one.
              setText(template.query);
              input.current?.focus();
            }
          }}
        >
          <option value="">Insert a template…</option>
          {CYPHER_TEMPLATES.map((template, index) => (
            <option key={template.name} value={index}>
              {template.name}
            </option>
          ))}
        </select>
        <span className="hint">
          <code>RETURN m, s</code> → graph · <code>RETURN a, b</code> columns → table ·
          <code>$org</code> = active organization
        </span>

        {/* Collapsed by default: the two questions below are asked once, and
            answering them inline beats a link out to a README. */}
        <details className="cypher__help">
          <summary>When does Cypher beat search?</summary>
          <div className="cypher__help-body">
            <p>
              <b>Cypher <code>CONTAINS</code> is Ctrl-F.</b> It matches exact
              characters, so every word you add is another constraint. A sentence
              finds nothing unless someone typed that sentence.
            </p>
            <p>
              <b>Search compares meaning.</b> Your words are never looked for —
              the text becomes numbers describing what it is <i>about</i>. Every
              word you add is more evidence about the topic, so longer queries get{" "}
              <i>better</i> results.
            </p>
            <table className="cypher__help-table">
              <thead>
                <tr><th /><th>Cypher <code>CONTAINS</code></th><th>Search box</th></tr>
              </thead>
              <tbody>
                <tr><td>matches</td><td>exact strings</td><td>related meaning</td></tr>
                <tr><td>needs</td><td>the original wording</td><td>your own wording</td></tr>
                <tr><td>longer query</td><td>fewer hits, fast to zero</td><td>better hits</td></tr>
                <tr><td>use for</td><td>an error code, a filename, an id</td>
                    <td>“why did the thing break”</td></tr>
              </tbody>
            </table>
            <p className="hint">
              Cypher is also the only way to ask about <b>relationships</b> —
              which files two sessions share, what flows into what. Search ranks
              nodes; Cypher walks edges. Scope yours with{" "}
              <code>WHERE x.orgId = $org</code>: node results are filtered to the
              active organization only after the query runs, and a table of
              scalars is not filtered at all.
            </p>
          </div>
        </details>
      </div>
      <div className="cypher__row">
        <textarea
          ref={input}
          className="textarea"
          spellCheck={false}
          placeholder="Read-only Cypher — pick a template above, or type your own (Ctrl/Cmd+Enter to run)"
          value={text}
          onChange={(event) => setText(event.target.value)}
          onKeyDown={(event) => {
            if ((event.ctrlKey || event.metaKey) && event.key === "Enter") run();
          }}
        />
        <button type="button" className="button button--primary" onClick={run} disabled={busy}>
          Run
        </button>
      </div>
    </section>
  );
}
