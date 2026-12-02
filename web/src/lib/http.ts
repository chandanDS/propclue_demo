// One way to call the API from every page. Relative paths, cookies included, the CSRF header
// on anything that changes data, and errors as plain sentences from the server.

export class HttpError extends Error {
  constructor(message: string, public status: number) { super(message); }
}

const FALLBACK = "Something went wrong. Try again in a moment.";

let refreshing: Promise<boolean> | null = null;
function ended() {
  if (typeof window !== "undefined") window.dispatchEvent(new Event("propclue:session-ended"));
}
async function refreshAccess(): Promise<boolean> {
  if (refreshing) return refreshing;
  const rotate = async () => {
    try {
      // A previous tab may already have renewed the shared HttpOnly cookies while we waited.
      const current = await fetch("/api/me", { credentials: "same-origin", cache: "no-store" });
      if (current.ok && (await current.json()).user) return true;
      const response = await fetch("/api/auth/refresh", { method: "POST", credentials: "same-origin",
        cache: "no-store", headers: { "X-PropClue": "1" } });
      return response.ok;
    } catch { return false; }
  };
  const locks = typeof navigator !== "undefined" ? navigator.locks : undefined;
  refreshing = (locks ? locks.request("propclue-session-refresh", rotate) : rotate()).finally(() => { refreshing = null; });
  return refreshing;
}

async function request<T>(method: string, path: string, body?: unknown, retried = false): Promise<T> {
  const headers: Record<string, string> = {};
  if (method !== "GET") headers["X-PropClue"] = "1";
  let payload: BodyInit | undefined;
  if (body instanceof FormData) payload = body;
  else if (body !== undefined) { headers["Content-Type"] = "application/json"; payload = JSON.stringify(body); }
  let response: Response;
  try {
    response = await fetch(path, { method, headers, body: payload, credentials: "same-origin" });
  } catch {
    throw new HttpError("We can't reach PropClue right now. Check your connection and try again.", 0);
  }
  const canRenew = !retried && !path.startsWith("/api/auth/");
  if (response.status === 401 && canRenew) {
    if (await refreshAccess()) {
      if (method === "GET") return request<T>(method, path, body, true);
      throw new HttpError("Your session was renewed. Review the details and try this action again.", 409);
    }
    ended();
  }
  if (!response.ok) {
    let message = FALLBACK;
    try { message = (await response.json())?.error ?? FALLBACK; } catch { /* keep the fallback */ }
    throw new HttpError(message, response.status);
  }
  if (response.status === 204) return undefined as T;
  const type = response.headers.get("content-type") ?? "";
  const data = type.includes("application/json") ? await response.json() : await response.blob();
  if (path === "/api/me" && canRenew && !data.user && data.can_refresh) {
    if (await refreshAccess()) return request<T>(method, path, body, true);
    ended();
  }
  return data as T;
}

export const http = {
  get: <T>(path: string) => request<T>("GET", path),
  post: <T>(path: string, body?: unknown) => request<T>("POST", path, body ?? {}),
  put: <T>(path: string, body?: unknown) => request<T>("PUT", path, body ?? {}),
  patch: <T>(path: string, body?: unknown) => request<T>("PATCH", path, body ?? {}),
  del: <T>(path: string) => request<T>("DELETE", path),
};

/** Build a query string, skipping empty values. */
export function qs(params: Record<string, unknown>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === "" || (Array.isArray(value) && !value.length)) continue;
    search.set(key, Array.isArray(value) ? value.join(",") : String(value));
  }
  const text = search.toString();
  return text ? `?${text}` : "";
}
