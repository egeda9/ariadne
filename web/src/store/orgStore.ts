/**
 * The active organization.
 *
 * Everything the app does is relative to this, so it lives outside the query
 * cache and outside component state: the HTTP client reads it directly when
 * setting `X-Org-Id`, which is what makes it impossible to issue a scoped
 * request without one.
 *
 * Persisted, because "which client am I looking at" should survive a reload.
 */
import { create } from "zustand";

const STORAGE_KEY = "graphrag.org";

interface OrgState {
  /** null means nothing is selected — every operation is disabled. */
  activeId: string | null;
  select: (id: string | null) => void;
}

export const useOrgStore = create<OrgState>()((set) => ({
  activeId: window.localStorage.getItem(STORAGE_KEY),
  select: (id) => {
    if (id) window.localStorage.setItem(STORAGE_KEY, id);
    else window.localStorage.removeItem(STORAGE_KEY);
    set({ activeId: id });
  },
}));

/** For the HTTP client, which is not a React component. */
export const activeOrgId = (): string | null => useOrgStore.getState().activeId;
