/**
 * The header, in two tiers.
 *
 * Row one is search — the thing people came to do — plus the overflow menu that
 * holds everything rare or destructive. Row two is navigation and tools. The
 * split exists because ten identically-weighted buttons made "Reset DB" look
 * exactly like "Projects"; now the destructive action lives behind a menu, in
 * danger styling, nowhere near a routine click.
 */
import { useEffect, useRef, useState } from "react";
import { useGraphStore } from "@/store/graphStore";
import { useOrgStore } from "@/store/orgStore";
import { OrgPicker } from "@/features/organizations/OrgPicker";
import { Menu } from "@/shared/ui/Menu";
import {
  ClearIcon,
  CypherIcon,
  DangerIcon,
  ForceIcon,
  KnowledgeIcon,
  DownloadIcon,
  MoreIcon,
  ProjectsIcon,
  ReloadIcon,
  SearchIcon,
  TreeIcon,
  UploadIcon,
} from "@/shared/ui/icons";

interface Props {
  busy: boolean;
  cypherOpen: boolean;
  onSearch: (text: string) => void;
  onLoadProjects: () => void;
  onLoadKnowledge: () => void;
  onToggleCypher: () => void;
  onUploadMarkdown: (file: File) => void;
  onImport: () => void;
  onReloadKnowledge: () => void;
  onEmbed: () => void;
  onReset: () => void;
}

export function Header({
  busy,
  cypherOpen,
  onSearch,
  onLoadProjects,
  onLoadKnowledge,
  onToggleCypher,
  onUploadMarkdown,
  onImport,
  onReloadKnowledge,
  onEmbed,
  onReset,
}: Props) {
  const [text, setText] = useState("");
  const searchRef = useRef<HTMLInputElement>(null);
  const filePicker = useRef<HTMLInputElement>(null);
  const hasOrg = Boolean(useOrgStore((s) => s.activeId));
  const layout = useGraphStore((s) => s.layout);
  const setLayout = useGraphStore((s) => s.setLayout);
  const clear = useGraphStore((s) => s.clear);

  // "/" jumps to search, the way every tool with a search box behaves.
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      const typing = target?.matches("input, textarea, select, [contenteditable]");
      if (event.key === "/" && !typing) {
        event.preventDefault();
        searchRef.current?.focus();
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);

  return (
    <header className="header">
      <div className="header__row header__row--primary">
        <span className="brand">
          <span className="brand__mark" aria-hidden />
          GraphRAG
        </span>

        <OrgPicker />

        <form
          className="search"
          role="search"
          onSubmit={(event) => {
            event.preventDefault();
            if (text.trim()) onSearch(text.trim());
          }}
        >
          <span className="search__icon" aria-hidden>
            <SearchIcon />
          </span>
          <input
            ref={searchRef}
            className="search__input"
            value={text}
            onChange={(event) => setText(event.target.value)}
            placeholder={hasOrg ? "Search your sessions…" : "Select an organization first"}
            disabled={!hasOrg}
            aria-label="Search your sessions"
            title={
              "Searches by MEANING, not keywords — describe what you are after in " +
              "your own words and you do not need to guess the original wording.\n\n" +
              "WRITE A SENTENCE, NOT A KEYWORD. Unlike normal search, more words " +
              "make this better, not narrower: every extra word tells it more " +
              "about the topic. \"the load kept dying halfway\" beats \"load\".\n\n" +
              "Searches your conversations and your written-up knowledge (fixes, " +
              "decisions, how-tos, notes) together, best match first.\n\n" +
              "Finds nothing? The organization may not be embedded yet — see " +
              "'Embed messages for search' in the ⋯ menu."
            }
            aria-keyshortcuts="/"
          />
          {text ? (
            <button
              type="button"
              className="search__clear"
              aria-label="Clear search"
              onClick={() => {
                setText("");
                searchRef.current?.focus();
              }}
            >
              <ClearIcon size={13} />
            </button>
          ) : (
            <kbd className="search__hint" aria-hidden>
              /
            </kbd>
          )}
          <button type="submit" className="button button--primary" disabled={busy || !hasOrg}>
            Search
          </button>
        </form>

        {busy && <span className="spinner" role="status" aria-label="Working" />}

        <Menu
          disabled={!hasOrg}
          label="More actions"
          trigger={<MoreIcon />}
          items={[
            {
              label: "Load transcripts",
              hint: "import sessions from Claude Code, Codex…",
              title:
                "Reads your local AI-assistant conversation history and adds every " +
                "project, conversation and message to this organization. Only ever " +
                "adds — running it again picks up new conversations and leaves the " +
                "rest untouched. Loaded conversations are browsable straight away, " +
                "but are not searchable until you run 'Embed messages for search'.",
              icon: <DownloadIcon />,
              onSelect: onImport,
            },
            {
              label: "Reload curated documents",
              hint: "re-apply this org's examples/<org>/*.json",
              title:
                "Re-applies the prepared documents belonging to THIS organization " +
                "(the examples/<org>/ folder). Each organization has its own folder; " +
                "a new one has none, and that is normal — it starts empty rather " +
                "than inheriting another organization's documents.",
              icon: <ReloadIcon />,
              onSelect: onReloadKnowledge,
            },
            {
              label: "Embed messages for search",
              hint: "required before search finds anything",
              title:
                "Semantic search works by comparing MEANING, not keywords — which " +
                "is why 'the load kept dying' can find a message about a connection " +
                "timing out. To do that it needs a numeric fingerprint of each " +
                "message's meaning, and this is the one-time job that computes them.\n\n" +
                "Until a message has been through this, search cannot match it: it " +
                "is in the graph and you can click your way to it, but no question " +
                "will surface it.\n\n" +
                "Slow (about 2 seconds per message) but entirely local — nothing " +
                "leaves your machine. Runs in the background, newest conversations " +
                "first, and is safe to stop and restart.",
              icon: <SearchIcon />,
              onSelect: onEmbed,
            },
            {
              label: "Load a .md file",
              hint: "add a note to the graph",
              title:
                "Files a document you wrote — a runbook, a summary, meeting notes — " +
                "as a note in this organization. Notes are searched alongside your " +
                "conversations, so this is how knowledge that never came up in a " +
                "conversation still becomes findable.",
              icon: <UploadIcon />,
              onSelect: () => filePicker.current?.click(),
            },
            {
              label: "Reset database",
              hint: "wipe and rebuild everything",
              title:
                "DESTRUCTIVE. Deletes this organization's graph and rebuilds it from " +
                "the transcripts and its curated documents. Anything you renamed or " +
                "re-categorised by hand is lost, and embeddings must be rebuilt " +
                "afterwards. Use 'Load transcripts' for everyday updates instead.",
              icon: <DangerIcon />,
              danger: true,
              onSelect: onReset,
            },
          ]}
        />
        <input
          ref={filePicker}
          type="file"
          accept=".md,text/markdown"
          hidden
          onChange={(event) => {
            const file = event.target.files?.[0];
            event.target.value = "";
            if (file) onUploadMarkdown(file);
          }}
        />
      </div>

      <div className="header__row header__row--secondary">
        <nav className="group" aria-label="Views">
          <button
            type="button"
            className="button button--quiet"
            onClick={onLoadProjects}
            disabled={!hasOrg}
            title={
              "The verbatim record: your projects, and the conversations and " +
              "messages inside them. Click any node to expand what it connects to. " +
              "Browse this when you know roughly where to look."
            }
          >
            <ProjectsIcon />
            Projects
          </button>
          <button
            type="button"
            className="button button--quiet"
            onClick={onLoadKnowledge}
            disabled={!hasOrg}
            title={
              "The distilled layer: the fixes, decisions, how-tos and notes worth " +
              "keeping, and how they relate. Far smaller than the record — read this " +
              "to see what is known, rather than to answer one specific question."
            }
          >
            <KnowledgeIcon />
            Knowledge
          </button>
        </nav>

        <div className="group group--end">
          <div
            className="segmented"
            role="group"
            aria-label="Graph layout"
            title="How the graph arranges itself"
          >
            <button
              type="button"
              className={`segmented__option ${layout === "tree" ? "segmented__option--on" : ""}`}
              aria-pressed={layout === "tree"}
              disabled={!hasOrg}
              onClick={() => setLayout("tree")}
            >
              <TreeIcon />
              Tree
            </button>
            <button
              type="button"
              className={`segmented__option ${layout === "force" ? "segmented__option--on" : ""}`}
              aria-pressed={layout === "force"}
              disabled={!hasOrg}
              onClick={() => setLayout("force")}
            >
              <ForceIcon />
              Force
            </button>
          </div>

          <button
            type="button"
            className={`button button--quiet ${cypherOpen ? "button--on" : ""}`}
            aria-pressed={cypherOpen}
            disabled={!hasOrg}
            onClick={onToggleCypher}
            title="Run a read-only Cypher query"
          >
            <CypherIcon />
            Cypher
          </button>

          <button
            type="button"
            className="button button--quiet"
            disabled={!hasOrg}
            onClick={clear}
            title="Empty the canvas — your data is untouched"
          >
            <ClearIcon />
            Clear
          </button>
        </div>
      </div>
    </header>
  );
}
