/**
 * The only place `fetch` is called.
 *
 * Every failure becomes an `ApiError` carrying the server's `detail` and `kind`,
 * so components render one error shape instead of each inventing its own — and
 * the domain-error taxonomy the backend defines survives the network hop.
 */

/** Set by the app so the client can stamp requests without importing React. */
let readActiveOrg: () => string | null = () => null;

export function bindActiveOrg(reader: () => string | null): void {
  readActiveOrg = reader;
}

export class ApiError extends Error {
  readonly status: number;
  readonly kind: string;

  constructor(message: string, status: number, kind = "Error") {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.kind = kind;
  }

  /** 404/409 are the user's problem to resolve; 5xx and 503 may pass. */
  get retryable(): boolean {
    return this.status >= 500 || this.status === 0;
  }
}

interface RequestOptions {
  method?: "GET" | "POST" | "DELETE";
  body?: unknown;
  signal?: AbortSignal;
  /** Org endpoints define the tenancy; they must not be scoped by it. */
  unscoped?: boolean;
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { method = "GET", body, signal, unscoped = false } = options;

  const headers: Record<string, string> = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (!unscoped) {
    const org = readActiveOrg();
    // No header rather than a blank one: the server should say "nothing
    // selected", not "unknown organization ''".
    if (org) headers["X-Org-Id"] = org;
  }

  let response: Response;
  try {
    response = await fetch(path, {
      method,
      signal,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch (cause) {
    if (cause instanceof DOMException && cause.name === "AbortError") throw cause;
    throw new ApiError("the server is unreachable", 0, "NetworkError");
  }

  if (!response.ok) {
    let detail = `${response.status} ${response.statusText}`;
    let kind = "Error";
    try {
      const payload = (await response.json()) as { detail?: string; kind?: string };
      if (payload.detail) detail = payload.detail;
      if (payload.kind) kind = payload.kind;
    } catch {
      /* a non-JSON error body is still an error — keep the status line */
    }
    throw new ApiError(detail, response.status, kind);
  }

  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export const http = {
  get: <T>(path: string, signal?: AbortSignal) => request<T>(path, { signal }),
  post: <T>(path: string, body?: unknown, signal?: AbortSignal) =>
    request<T>(path, { method: "POST", body, signal }),
  /** Organization endpoints: they define tenancy, so they carry no org header. */
  orgs: {
    get: <T>(path: string, signal?: AbortSignal) =>
      request<T>(path, { signal, unscoped: true }),
    post: <T>(path: string, body?: unknown, signal?: AbortSignal) =>
      request<T>(path, { method: "POST", body, signal, unscoped: true }),
    delete: <T>(path: string, signal?: AbortSignal) =>
      request<T>(path, { method: "DELETE", signal, unscoped: true }),
  },
};

export function query(params: Record<string, string | number | undefined>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined) search.set(key, String(value));
  }
  const encoded = search.toString();
  return encoded ? `?${encoded}` : "";
}
