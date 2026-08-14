import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { App } from "@/app/App";
import { ApiError, bindActiveOrg } from "@/shared/api/client";
import { activeOrgId } from "@/store/orgStore";
import "@/app/styles.css";

// Every scoped request carries X-Org-Id; the client reads it from the store.
bindActiveOrg(activeOrgId);

const client = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 30_000,
      refetchOnWindowFocus: false,
      // A 404 or a validation error will not fix itself — only retry the ones
      // that might (network hiccups, a database still coming up).
      retry: (attempt, error) => attempt < 2 && error instanceof ApiError && error.retryable,
    },
  },
});

const container = document.getElementById("root");
if (!container) throw new Error("#root is missing from index.html");

createRoot(container).render(
  <StrictMode>
    <QueryClientProvider client={client}>
      <App />
    </QueryClientProvider>
  </StrictMode>,
);
