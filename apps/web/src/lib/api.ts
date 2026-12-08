import { z } from "zod";

/**
 * Typed VAS OS API client.
 * Relies on backend HttpOnly session cookies (`credentials: "include"`) for session persistence,
 * keeping any bearer token strictly in transient memory (never localStorage or sessionStorage).
 */

export interface UserSession {
  id: string;
  tenant_id: string;
  tenant_slug: string;
  email: string;
  display_name: string;
  role: "guest" | "member" | "manager" | "admin";
  timezone: string;
  proactive_enabled: boolean;
  memory_enabled: boolean;
  is_guest?: boolean;
  expires_at?: string | null;
  guest_request_limit?: number | null;
  guest_requests_remaining?: number | null;
}

export interface ApiErrorShape {
  code: string;
  message: string;
  details?: Record<string, unknown>;
  correlation_id?: string;
}

export class ApiClientError extends Error {
  code: string;
  status: number;
  details: Record<string, unknown>;

  constructor(status: number, err: ApiErrorShape) {
    super(err.message || `Request failed (${status})`);
    this.status = status;
    this.code = err.code || "api_error";
    this.details = err.details || {};
  }
}

/**
 * Prevent open redirects: allow only safe internal application paths under /app.
 */
export function getSafeRedirectPath(raw: string | null | undefined, fallback = "/app"): string {
  if (!raw || typeof raw !== "string") return fallback;
  const trimmed = raw.trim();
  if (!trimmed.startsWith("/app")) return fallback;
  if (trimmed.startsWith("//") || trimmed.includes("\\") || trimmed.includes("\r") || trimmed.includes("\n")) {
    return fallback;
  }
  try {
    const parsed = new URL(trimmed, "http://vas.local");
    if (parsed.origin !== "http://vas.local") return fallback;
    if (!parsed.pathname.startsWith("/app")) return fallback;
    return `${parsed.pathname}${parsed.search}${parsed.hash}`;
  } catch {
    return fallback;
  }
}

export class ApprovalRequiredError extends ApiClientError {
  readonly approvalId: string;
  readonly state = "awaiting_approval" as const;

  constructor(err: ApiErrorShape) {
    super(202, err);
    this.name = "ApprovalRequiredError";
    this.approvalId = String(err.details?.approval_id || "");
  }
}

const sessionSchema = z.object({
  id: z.string().min(1),
  tenant_id: z.string().min(1),
  tenant_slug: z.string().min(1),
  email: z.string().min(1),
  display_name: z.string(),
  role: z.enum(["guest", "member", "manager", "admin"]),
  timezone: z.string(),
  proactive_enabled: z.boolean(),
  memory_enabled: z.boolean(),
  is_guest: z.boolean().optional(),
  expires_at: z.string().nullable().optional(),
  guest_request_limit: z.number().nullable().optional(),
  guest_requests_remaining: z.number().nullable().optional(),
}).passthrough();

const tokensSchema = z.object({
  access_token: z.string().min(1),
  refresh_token: z.string().min(1),
});

function contractError(message: string): ApiClientError {
  return new ApiClientError(502, { code: "invalid_api_response", message });
}

function parseSession(value: unknown): UserSession {
  const result = sessionSchema.safeParse(value);
  if (!result.success) throw contractError("The API returned an invalid session. Check the backend connection and sign in again.");
  return result.data;
}

/** Public backend origin only; credentials must never be placed in this build-time setting. */
export function resolveApiUrl(path: string, configuredBase = ""): string {
  if (!path.startsWith("/") || path.startsWith("//") || /[\\\r\n#]/.test(path)) {
    throw new ApiClientError(0, { code: "invalid_api_path", message: "Invalid API request path." });
  }
  const raw = configuredBase.trim();
  if (!raw) return path;
  let base: URL;
  try { base = new URL(raw); } catch {
    throw new ApiClientError(0, { code: "invalid_api_base", message: "VITE_API_BASE_URL must be an absolute backend URL." });
  }
  const local = ["localhost", "127.0.0.1", "[::1]"].includes(base.hostname);
  if ((base.protocol !== "https:" && !(base.protocol === "http:" && local)) || base.username || base.password || base.search || base.hash) {
    throw new ApiClientError(0, { code: "invalid_api_base", message: "Use an HTTPS backend URL without credentials, query parameters, or a fragment (local HTTP is allowed)." });
  }
  return `${base.href.replace(/\/+$/, "")}${path}`;
}

type SessionExpiredListener = () => void;

export class VasApiClient {
  private accessToken: string | null = null;
  private refreshToken: string | null = null;
  private sessionExpiredListener: SessionExpiredListener | null = null;
  private refreshPromise: Promise<boolean> | null = null;
  private sessionRevision = 0;

  constructor(private readonly baseUrl = import.meta.env.VITE_API_BASE_URL || "") {}

  url(path: string): string { return resolveApiUrl(path, this.baseUrl); }

  setSessionExpiredListener(listener: SessionExpiredListener | null) {
    this.sessionExpiredListener = listener;
  }

  setTokens(access: string | null, refresh: string | null) {
    this.sessionRevision++;
    this.accessToken = access;
    this.refreshToken = refresh;
  }

  getAccessToken(): string | null { return this.accessToken; }

  async restoreSession(): Promise<UserSession | null> {
    try {
      const data = await this.request<{ authenticated: boolean; user: UserSession | null }>(
        "/api/v1/auth/session",
        { method: "GET" },
        false,
        false
      );
      if (data.authenticated && data.user) {
        return parseSession(data.user);
      }
      this.setTokens(null, null);
      return null;
    } catch {
      this.setTokens(null, null);
      return null;
    }
  }

  private async fetchResponse(path: string, init: RequestInit, retryOn401: boolean, notifyExpired: boolean): Promise<Response> {
    const sentToken = this.accessToken;
    const headers = new Headers(init.headers || {});
    if (sentToken) headers.set("Authorization", `Bearer ${sentToken}`);
    if (init.body && !(init.body instanceof FormData) && !headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }
    const res = await fetch(this.url(path), { ...init, headers, credentials: "include" });
    if (res.status === 401 && retryOn401) {
      // A slower request can return its old 401 after another request already refreshed.
      const hasNewToken = this.accessToken !== null && this.accessToken !== sentToken;
      if (hasNewToken || await this.tryRefresh()) return this.fetchResponse(path, init, false, notifyExpired);
      if (notifyExpired) this.sessionExpiredListener?.();
    }
    return res;
  }

  private async parseJson(res: Response): Promise<unknown> {
    const text = await res.text();
    if (res.status === 204 && !text) return undefined;
    const type = res.headers.get("content-type") || "";
    if (!/\bapplication\/(?:[\w.-]+\+)?json\b/i.test(type)) {
      throw contractError("The API returned a non-JSON response. Check that the frontend is connected to the backend, not the HTML fallback page.");
    }
    let parsed: unknown;
    try { parsed = JSON.parse(text); } catch {
      throw contractError("The API returned invalid JSON. Please retry or check the server logs.");
    }
    const envelope = parsed && typeof parsed === "object" ? (parsed as { error?: ApiErrorShape }).error : undefined;
    if (envelope && typeof envelope === "object" && typeof envelope.code === "string") {
      if (envelope.code === "approval_required") throw new ApprovalRequiredError(envelope);
      throw new ApiClientError(res.status, envelope);
    }
    if (!res.ok) {
      const detail = (parsed as { detail?: unknown })?.detail;
      let message = res.statusText || `Request failed (${res.status})`;
      if (typeof detail === "string") message = detail;
      else if (Array.isArray(detail) && detail[0] && typeof detail[0] === "object") message = String(detail[0].msg || message);
      throw new ApiClientError(res.status, { code: "http_error", message });
    }
    return parsed;
  }

  async request<T>(path: string, init: RequestInit = {}, retryOn401 = true, notifyExpired = true): Promise<T> {
    return await this.parseJson(await this.fetchResponse(path, init, retryOn401, notifyExpired)) as T;
  }

  private async tryRefresh(): Promise<boolean> {
    if (this.refreshPromise) return this.refreshPromise;
    this.refreshPromise = this.performRefresh();
    try { return await this.refreshPromise; } finally { this.refreshPromise = null; }
  }

  private async performRefresh(): Promise<boolean> {
    const revision = this.sessionRevision;
    const res = await fetch(this.url("/api/v1/auth/refresh"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      credentials: "include",
      body: JSON.stringify(this.refreshToken ? { refresh_token: this.refreshToken } : {}),
    });
    if (res.status === 401 || res.status === 403) {
      if (revision === this.sessionRevision) this.setTokens(null, null);
      return revision !== this.sessionRevision && this.accessToken !== null;
    }
    const parsed = tokensSchema.safeParse(await this.parseJson(res));
    if (!parsed.success) throw contractError("The API returned invalid refresh tokens.");
    // Do not overwrite a login/logout that happened while refreshing.
    if (revision !== this.sessionRevision) return this.accessToken !== null;
    this.setTokens(parsed.data.access_token, parsed.data.refresh_token);
    return true;
  }

  private acceptAuthResponse(value: unknown): UserSession {
    const tokens = tokensSchema.safeParse(value);
    if (!tokens.success) throw contractError("The API returned invalid authentication tokens.");
    const user = parseSession((value as { user?: unknown }).user);
    this.setTokens(tokens.data.access_token, tokens.data.refresh_token);
    return user;
  }

  async register(name: string, email: string, password: string, confirmPassword: string): Promise<UserSession> {
    return this.acceptAuthResponse(await this.request("/api/v1/auth/register", {
      method: "POST", body: JSON.stringify({ name, email, password, confirm_password: confirmPassword }),
    }, false, false));
  }

  async login(email: string, password: string, tenantSlug?: string): Promise<UserSession> {
    const payload: Record<string, string> = { email, password };
    if (tenantSlug?.trim()) payload.tenant_slug = tenantSlug.trim();
    return this.acceptAuthResponse(await this.request("/api/v1/auth/login", {
      method: "POST", body: JSON.stringify(payload),
    }, false, false));
  }

  async startDemoSession(): Promise<UserSession> {
    return this.acceptAuthResponse(await this.request("/api/v1/auth/demo-session", { method: "POST" }, false, false));
  }

  async updateProfile(payload: { display_name?: string; timezone?: string }): Promise<UserSession> {
    return parseSession(await this.request("/api/v1/auth/me", { method: "PATCH", body: JSON.stringify(payload) }));
  }

  async logout(): Promise<void> {
    const refresh = this.refreshToken;
    try {
      await this.request("/api/v1/auth/logout", {
        method: "POST", body: JSON.stringify(refresh ? { refresh_token: refresh } : {}),
      }, false, false);
    } catch { /* Local credentials are cleared even if the server cannot be reached. */ }
    finally { this.setTokens(null, null); }
  }

  get<T>(path: string): Promise<T> { return this.request<T>(path, { method: "GET" }); }
  post<T>(path: string, body?: unknown): Promise<T> {
    return this.request<T>(path, {
      method: "POST", body: body instanceof FormData ? body : body !== undefined ? JSON.stringify(body) : undefined,
    });
  }
  put<T>(path: string, body?: unknown): Promise<T> {
    return this.request<T>(path, { method: "PUT", body: body !== undefined ? JSON.stringify(body) : undefined });
  }
  patch<T>(path: string, body?: unknown): Promise<T> {
    return this.request<T>(path, { method: "PATCH", body: body !== undefined ? JSON.stringify(body) : undefined });
  }
  delete<T>(path: string): Promise<T> { return this.request<T>(path, { method: "DELETE" }); }

  async fetchSseEvents(runId: string, cursor = 0): Promise<Array<Record<string, unknown>>> {
    const res = await this.fetchResponse(`/api/v1/runs/${encodeURIComponent(runId)}/events?cursor=${cursor}`, { method: "GET" }, true, true);
    if (!res.ok) { await this.parseJson(res); return []; }
    if (!(res.headers.get("content-type") || "").includes("text/event-stream")) throw contractError("The API returned an invalid event stream.");
    const raw = await res.text();
    const events: Array<Record<string, unknown>> = [];
    for (const block of raw.split(/\r?\n\r?\n/)) {
      const data = block.split(/\r?\n/).filter((line) => line.startsWith("data:")).map((line) => line.slice(5).trim()).join("\n");
      if (data) {
        try { events.push(JSON.parse(data)); } catch { throw contractError("The API returned a malformed run event."); }
      }
    }
    return events;
  }
}

export const api = new VasApiClient();
