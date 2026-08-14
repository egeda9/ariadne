/**
 * The organization picker — switch, create, rename, delete.
 *
 * Everything the app does is relative to the choice made here, so it sits first
 * in the header and states plainly when nothing is chosen. The full CRUD lives
 * in this one menu because an organization is not something you should have to
 * drop to a terminal to manage.
 *
 * Renaming changes the display name only. The id is what every node is stamped
 * with, so it is fixed for the org's lifetime — the form says so rather than
 * letting you discover it by orphaning a graph.
 */
import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError } from "@/shared/api/client";
import { api, keys } from "@/shared/api/endpoints";
import type { Organization } from "@/shared/api/types";
import { ChevronIcon, ClearIcon } from "@/shared/ui/icons";
import { ConfirmDialog } from "@/shared/ui/ConfirmDialog";
import { useGraphStore } from "@/store/graphStore";
import { useOrgStore } from "@/store/orgStore";

export function OrgPicker() {
  const client = useQueryClient();
  const activeId = useOrgStore((s) => s.activeId);
  const select = useOrgStore((s) => s.select);
  const clearCanvas = useGraphStore((s) => s.clear);
  const setStatus = useGraphStore((s) => s.setStatus);

  const [open, setOpen] = useState(false);
  const [creating, setCreating] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [deleting, setDeleting] = useState<Organization | null>(null);
  const root = useRef<HTMLDivElement>(null);

  const orgs = useQuery({
    queryKey: keys.orgs,
    queryFn: ({ signal }) => api.orgs.list(signal),
    staleTime: 30_000,
  });

  const active = orgs.data?.find((o) => o.id === activeId) ?? null;

  // A stored id can outlive the org it names (deleted here or elsewhere). Drop
  // the selection rather than leaving the app pointed at a tenant that is gone.
  useEffect(() => {
    if (orgs.data && activeId && !orgs.data.some((o) => o.id === activeId)) {
      select(null);
      clearCanvas();
    }
  }, [orgs.data, activeId, select, clearCanvas]);

  useEffect(() => {
    if (!open) return;
    const dismiss = (event: MouseEvent) => {
      if (!root.current?.contains(event.target as Node)) close();
    };
    document.addEventListener("mousedown", dismiss);
    return () => document.removeEventListener("mousedown", dismiss);
  }, [open]);

  const close = () => {
    setOpen(false);
    setCreating(false);
    setEditingId(null);
    setError(null);
  };

  const fail = (cause: unknown) =>
    setError(cause instanceof ApiError ? cause.message : String(cause));

  const create = useMutation({
    mutationFn: (name: string) => api.orgs.create(name),
    onSuccess: (org) => {
      void client.invalidateQueries({ queryKey: keys.orgs });
      switchTo(org.id, org.name);
      setCreating(false);
      setDraft("");
      setStatus(
        `created “${org.name}” — load data with: python backfill.py --org ${org.id}`,
        "success",
      );
    },
    onError: fail,
  });

  const rename = useMutation({
    mutationFn: ({ id, name }: { id: string; name: string }) => api.orgs.rename(id, name),
    onSuccess: (org) => {
      void client.invalidateQueries({ queryKey: keys.orgs });
      setEditingId(null);
      setDraft("");
      setStatus(`renamed to “${org.name}”`, "success");
    },
    onError: fail,
  });

  const remove = useMutation({
    mutationFn: (org: Organization) => api.orgs.remove(org.id, org.name),
    onSuccess: (result) => {
      void client.invalidateQueries({ queryKey: keys.orgs });
      if (result.id === activeId) {
        select(null);
        clearCanvas();
      }
      setDeleting(null);
      setStatus(
        `deleted “${result.name}” and ${result.nodesDeleted} node(s)`,
        "success",
      );
    },
    onError: (cause) => {
      setDeleting(null);
      setStatus(cause instanceof ApiError ? cause.message : String(cause), "error");
    },
  });

  const switchTo = (id: string, label: string) => {
    if (id === activeId) return close();
    select(id);
    // Anything on the canvas belongs to the previous org; keep none of it.
    clearCanvas();
    void client.invalidateQueries();
    close();
    setStatus(`switched to ${label}`);
  };

  const startRename = (org: Organization) => {
    setError(null);
    setCreating(false);
    setEditingId(org.id);
    setDraft(org.name);
  };

  return (
    <div className="org" ref={root}>
      <button
        type="button"
        className={`org__trigger ${active ? "" : "org__trigger--empty"}`}
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => (open ? close() : setOpen(true))}
      >
        <span className="org__label">
          {active ? active.name : orgs.isLoading ? "loading…" : "Select an organization"}
        </span>
        <ChevronIcon />
      </button>

      {open && (
        <div className="org__menu" role="menu">
          {orgs.data?.length ? (
            <ul className="org__list">
              {orgs.data.map((org) =>
                editingId === org.id ? (
                  <li key={org.id}>
                    <form
                      className="org__edit"
                      onSubmit={(event) => {
                        event.preventDefault();
                        setError(null);
                        const name = draft.trim();
                        if (name && name !== org.name) rename.mutate({ id: org.id, name });
                        else setEditingId(null);
                      }}
                    >
                      <input
                        className="input"
                        autoFocus
                        value={draft}
                        maxLength={60}
                        aria-label={`New name for ${org.name}`}
                        disabled={rename.isPending}
                        onChange={(event) => setDraft(event.target.value)}
                        onKeyDown={(event) => {
                          if (event.key === "Escape") {
                            event.stopPropagation();
                            setEditingId(null);
                          }
                        }}
                      />
                      <div className="org__edit-actions">
                        <button
                          type="submit"
                          className="button button--primary button--small"
                          disabled={rename.isPending}
                        >
                          Save
                        </button>
                        <button
                          type="button"
                          className="button button--small"
                          disabled={rename.isPending}
                          onClick={() => setEditingId(null)}
                        >
                          Cancel
                        </button>
                        <span className="hint">id stays {org.id}</span>
                      </div>
                    </form>
                  </li>
                ) : (
                  <li key={org.id} className="org__row">
                    <button
                      type="button"
                      role="menuitemradio"
                      aria-checked={org.id === activeId}
                      className={`org__item ${org.id === activeId ? "org__item--on" : ""}`}
                      onClick={() => switchTo(org.id, org.name)}
                    >
                      <span className="org__name">{org.name}</span>
                      <span className="org__counts">
                        {org.sessions} sessions · {org.knowledge} knowledge
                      </span>
                    </button>
                    <span className="org__row-actions">
                      <button
                        type="button"
                        className="link-button"
                        aria-label={`Rename ${org.name}`}
                        onClick={() => startRename(org)}
                      >
                        Rename
                      </button>
                      <button
                        type="button"
                        className="icon-button icon-button--danger"
                        aria-label={`Delete ${org.name}`}
                        title={`Delete ${org.name}`}
                        onClick={() => setDeleting(org)}
                      >
                        <ClearIcon size={13} />
                      </button>
                    </span>
                  </li>
                ),
              )}
            </ul>
          ) : (
            !orgs.isLoading && (
              <p className="hint org__empty">No organizations yet. Create one to begin.</p>
            )
          )}

          {creating ? (
            <form
              className="org__create"
              onSubmit={(event) => {
                event.preventDefault();
                setError(null);
                if (draft.trim()) create.mutate(draft.trim());
              }}
            >
              <input
                className="input"
                autoFocus
                value={draft}
                maxLength={60}
                placeholder="Organization name"
                aria-label="New organization name"
                onChange={(event) => setDraft(event.target.value)}
                onKeyDown={(event) => event.key === "Escape" && setCreating(false)}
              />
              <button
                type="submit"
                className="button button--primary button--small"
                disabled={create.isPending}
              >
                Create
              </button>
            </form>
          ) : (
            <button
              type="button"
              className="org__add"
              onClick={() => {
                setError(null);
                setEditingId(null);
                setDraft("");
                setCreating(true);
              }}
            >
              + New organization
            </button>
          )}

          {error && <p className="hint hint--error org__error">{error}</p>}
        </div>
      )}

      {/* Rendered only while a delete is pending: a closed <dialog> still keeps
          its contents in the DOM, and "Delete “undefined”?" is reachable text. */}
      {deleting && (
      <ConfirmDialog
        open
        danger
        title={`Delete “${deleting.name}”?`}
        confirmPhrase={isEmpty(deleting) ? undefined : deleting.name}
        confirmLabel="Delete organization"
        body={
          <>
            <p>
              This permanently removes the organization and everything inside it.
              Other organizations are untouched.
            </p>
            {!isEmpty(deleting) && (
              <ul>
                <li>{deleting.sessions} session(s)</li>
                <li>{deleting.messages} message(s)</li>
                <li>{deleting.knowledge} knowledge item(s)</li>
              </ul>
            )}
            {isEmpty(deleting) && <p className="hint">It holds no data.</p>}
          </>
        }
        onCancel={() => setDeleting(null)}
        onConfirm={() => remove.mutate(deleting)}
      />
      )}
    </div>
  );
}

const isEmpty = (org: Organization) =>
  !(org.sessions || org.messages || org.knowledge);
