import { getToken, setRefreshToken, setToken } from "@/auth/token";

const API_BASE = "/api";

export const UNAUTHORIZED_EVENT = "lncrawl:unauthorized";

export class ApiError extends Error {
  readonly status: number;
  readonly payload: unknown;

  constructor(status: number, message: string, payload: unknown = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.payload = payload;
  }
}

type RequestOptions = Omit<RequestInit, "body"> & {
  json?: unknown;
  body?: BodyInit | null;
};

function errorMessage(payload: unknown, fallback: string): string {
  if (payload && typeof payload === "object") {
    const record = payload as Record<string, unknown>;
    if (typeof record.error === "string" && record.error) return record.error;
    if (typeof record.detail === "string" && record.detail) return record.detail;
    // FastAPI validation errors: [{"loc": [...], "msg": "...", "type": "..."}]
    if (Array.isArray(record.detail)) {
      const first = record.detail[0];
      if (first && typeof first === "object") {
        const message = (first as Record<string, unknown>).msg;
        if (typeof message === "string" && message) return message;
      }
    }
  }
  return fallback;
}

export async function apiFetch<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { json, headers: inputHeaders, ...rest } = options;
  const headers = new Headers(inputHeaders);
  const token = getToken();

  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (json !== undefined) headers.set("Content-Type", "application/json");

  const response = await fetch(`${API_BASE}${path}`, {
    ...rest,
    headers,
    body: json !== undefined ? JSON.stringify(json) : rest.body,
  });

  const refreshed = response.headers.get("X-Refresh-Token");
  if (refreshed) {
    setToken(refreshed);
    setRefreshToken(refreshed);
  }

  if (!response.ok) {
    // Only the token that made this request may end the session. A stale
    // response arriving after a fresh sign-in must not clear the new token.
    if (response.status === 401 && token && token === getToken()) {
      window.dispatchEvent(new Event(UNAUTHORIZED_EVENT));
    }
    let payload: unknown = null;
    const type = response.headers.get("Content-Type") ?? "";
    if (type.includes("application/json")) {
      payload = await response.json().catch(() => null);
    }
    throw new ApiError(
      response.status,
      errorMessage(payload, response.statusText || `Request failed (${response.status})`),
      payload,
    );
  }

  if (response.status === 204) return undefined as T;

  const type = response.headers.get("Content-Type") ?? "";
  if (type.includes("application/json")) return (await response.json()) as T;
  return (await response.text()) as T;
}
