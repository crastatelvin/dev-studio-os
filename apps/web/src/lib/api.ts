export const HUMAN_TOKEN_KEY = "studio.humanToken";

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly detail: unknown;
  readonly requiresAuth: boolean;
  readonly retryable: boolean;

  constructor(message: string, status: number, code: string, detail: unknown = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.detail = detail;
    this.requiresAuth = status === 401 || status === 403;
    this.retryable = status === 0 || status === 429 || status >= 500;
  }
}

export function getHumanToken(): string {
  try {
    return window.localStorage.getItem(HUMAN_TOKEN_KEY) ?? "";
  } catch {
    return "";
  }
}

export function setHumanToken(token: string | null): void {
  try {
    if (token && token.trim()) window.localStorage.setItem(HUMAN_TOKEN_KEY, token.trim());
    else window.localStorage.removeItem(HUMAN_TOKEN_KEY);
  } catch {
    // A locked-down browser without storage still works for this tab via explicit headers.
  }
}

export function hasHumanToken(): boolean {
  return getHumanToken().length > 0;
}

export interface ApiRequestInit extends Omit<RequestInit, "body"> {
  body?: unknown;
  auth?: boolean;
}

const CACHE_PREFIX = "studio.cache:";

function getCsrfToken(): string {
  try {
    const match = document.cookie.match(/(?:^|; )studio_csrf=([^;]+)/);
    return match && match[1] ? decodeURIComponent(match[1]) : "";
  } catch {
    return "";
  }
}

function cacheKey(path: string): string {
  return CACHE_PREFIX + path;
}

function readCache<T>(path: string): { data: T; cachedAt: number } | null {
  try {
    const raw = window.localStorage.getItem(cacheKey(path));
    if (!raw) return null;
    const parsed = JSON.parse(raw) as { data: T; cachedAt: number };
    if (typeof parsed.cachedAt !== "number") return null;
    return parsed;
  } catch {
    return null;
  }
}

function writeCache(path: string, data: unknown): void {
  try {
    window.localStorage.setItem(
      cacheKey(path),
      JSON.stringify({ data, cachedAt: Date.now() }),
    );
  } catch {
    // Storage may be unavailable or full; offline caching is best-effort.
  }
}

function messageFromPayload(payload: unknown, fallback: string): { message: string; code: string } {
  if (typeof payload === "object" && payload !== null) {
    const record = payload as Record<string, unknown>;
    const message = typeof record.message === "string" ? record.message : fallback;
    const code = typeof record.code === "string" ? record.code : "studio.error";
    return { message, code };
  }
  if (typeof payload === "string" && payload.trim()) return { message: payload, code: "studio.error" };
  return { message: fallback, code: "studio.error" };
}

async function apiRequest<T>(
  path: string,
  init: ApiRequestInit = {},
): Promise<{ readonly response: Response; readonly data: T }> {
  const headers = new Headers(init.headers);
  if (init.body !== undefined && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const token = getHumanToken();
  if (init.auth !== false && token && !headers.has("Authorization")) {
    headers.set("Authorization", "Bearer " + token);
  }
  const method = (init.method ?? "GET").toUpperCase();
  if (method !== "GET" && method !== "HEAD") {
    const csrf = getCsrfToken();
    if (csrf && !headers.has("X-CSRF-Token")) headers.set("X-CSRF-Token", csrf);
  }
  const { body: rawBody, ...requestRest } = init;
  const requestInit: RequestInit = { ...requestRest, headers };
  if (rawBody !== undefined) requestInit.body = JSON.stringify(rawBody);
  if (method !== "GET" && typeof navigator !== "undefined" && navigator.onLine === false) {
    throw new ApiError("You are offline. Reconnect to act.", 0, "studio.offline");
  }
  let response: Response;
  try {
    response = await fetch(path, requestInit);
  } catch (error) {
    if (method === "GET") {
      const cached = readCache<T>(path);
      if (cached) {
        try {
          window.dispatchEvent(
            new CustomEvent("studio:offline-cache", {
              detail: { path, cachedAt: cached.cachedAt },
            }),
          );
        } catch {
          // Private browsing can restrict CustomEvent dispatch.
        }
        return {
          response: new Response(null, { status: 200 }),
          data: cached.data,
        };
      }
    }
    throw new ApiError(
      error instanceof Error ? error.message : "Network unavailable",
      0,
      "studio.network",
    );
  }
  if (!response.ok) {
    let payload: unknown = null;
    try {
      payload = await response.json();
    } catch {
      payload = null;
    }
    const { message, code } = messageFromPayload(payload, "Request failed (" + response.status + ")");
    if (response.status === 401 || response.status === 403) {
      try {
        window.dispatchEvent(
          new CustomEvent("studio:auth-expired", { detail: { status: response.status, path } }),
        );
      } catch {
        // Private browsing can restrict CustomEvent dispatch; the error still throws.
      }
    }
    throw new ApiError(message, response.status, code, payload);
  }
  if (response.status === 204) return { response, data: undefined as T };
  const data = (await response.json()) as T;
  if (method === "GET") writeCache(path, data);
  return { response, data };
}

export async function apiFetch<T>(path: string, init: ApiRequestInit = {}): Promise<T> {
  return (await apiRequest<T>(path, init)).data;
}

export async function apiFetchWithMeta<T>(
  path: string,
  init: ApiRequestInit = {},
): Promise<{ readonly data: T; readonly total: number | null }> {
  const { response, data } = await apiRequest<T>(path, init);
  const header = response.headers.get("X-Total-Count");
  const parsed = header === null ? NaN : Number(header);
  return { data, total: Number.isFinite(parsed) ? parsed : null };
}

export async function apiGet<T>(path: string): Promise<T> {
  return apiFetch<T>(path, { method: "GET" });
}

export async function apiPost<T>(path: string, body?: unknown): Promise<T> {
  return apiFetch<T>(path, { method: "POST", body });
}

export async function apiPatch<T>(path: string, body: unknown): Promise<T> {
  return apiFetch<T>(path, { method: "PATCH", body });
}
