/**
 * Typed VAS OS API client.
 * Relies on backend HttpOnly SameSite=Lax cookies (`credentials: "include"`) for session persistence,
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

type SessionExpiredListener = () => void;

class VasApiClient {
  private accessToken: string | null = null;
  private refreshToken: string | null = null;
  private sessionExpiredListener: SessionExpiredListener | null = null;

  setSessionExpiredListener(listener: SessionExpiredListener | null) {
    this.sessionExpiredListener = listener;
  }

  setTokens(access: string | null, refresh: string | null) {
    this.accessToken = access;
    this.refreshToken = refresh;
  }

  getAccessToken(): string | null {
    return this.accessToken;
  }

  async restoreSession(): Promise<UserSession | null> {
    try {
      const data = await this.request<{ authenticated: boolean; user: UserSession | null }>(
        "/api/v1/auth/session",
        { method: "GET" },
        false,
        false
      );
      if (data.authenticated && data.user) {
        return data.user;
      }
      this.setTokens(null, null);
      return null;
    } catch {
      this.setTokens(null, null);
      return null;
    }
  }

  async request<T>(
    path: string,
    init: RequestInit = {},
    retryOn401 = true,
    notifyExpired = true
  ): Promise<T> {
    const headers = new Headers(init.headers || {});
    if (this.accessToken) {
      headers.set("Authorization", `Bearer ${this.accessToken}`);
    }
    if (init.body && !(init.body instanceof FormData) && !headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }

    const res = await fetch(path, { ...init, headers, credentials: "include" });
    if (res.status === 401 && retryOn401) {
      const refreshed = await this.tryRefresh();
      if (refreshed) {
        return this.request<T>(path, init, false, notifyExpired);
      }
      if (notifyExpired && this.sessionExpiredListener) {
        this.sessionExpiredListener();
      }
    }

    const text = await res.text();
    let parsed: unknown = {};
    if (text) {
      try {
        parsed = JSON.parse(text);
      } catch {
        parsed = text;
      }
    }

    if (!res.ok) {
      const envelope = (parsed as { error?: ApiErrorShape })?.error;
      const detail = (parsed as { detail?: unknown })?.detail;
      let fallbackMsg = typeof parsed === "string" ? parsed : res.statusText;
      if (Array.isArray(detail) && detail.length > 0 && typeof detail[0] === "object" && detail[0] !== null) {
        fallbackMsg = String((detail[0] as { msg?: string }).msg || fallbackMsg);
      } else if (typeof detail === "string") {
        fallbackMsg = detail;
      }
      throw new ApiClientError(
        res.status,
        envelope || { code: "http_error", message: fallbackMsg }
      );
    }

    return parsed as T;
  }

  private async tryRefresh(): Promise<boolean> {
    try {
      const res = await fetch("/api/v1/auth/refresh", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "include",
        body: JSON.stringify(this.refreshToken ? { refresh_token: this.refreshToken } : {}),
      });
      if (!res.ok) {
        this.setTokens(null, null);
        return false;
      }
      const data = (await res.json()) as { access_token: string; refresh_token: string };
      this.setTokens(data.access_token, data.refresh_token);
      return true;
    } catch {
      return false;
    }
  }

  async register(
    name: string,
    email: string,
    password: string,
    confirmPassword: string
  ): Promise<UserSession> {
    const data = await this.request<{
      access_token: string;
      refresh_token: string;
      user: UserSession;
    }>(
      "/api/v1/auth/register",
      {
        method: "POST",
        body: JSON.stringify({
          name,
          email,
          password,
          confirm_password: confirmPassword,
        }),
      },
      false,
      false
    );
    this.setTokens(data.access_token, data.refresh_token);
    return data.user;
  }

  async login(email: string, password: string, tenantSlug?: string): Promise<UserSession> {
    const payload: Record<string, string> = { email, password };
    if (tenantSlug && tenantSlug.trim()) {
      payload.tenant_slug = tenantSlug.trim();
    }
    const data = await this.request<{
      access_token: string;
      refresh_token: string;
      user: UserSession;
    }>(
      "/api/v1/auth/login",
      {
        method: "POST",
        body: JSON.stringify(payload),
      },
      false,
      false
    );
    this.setTokens(data.access_token, data.refresh_token);
    return data.user;
  }

  async startDemoSession(): Promise<UserSession> {
    const data = await this.request<{
      access_token: string;
      refresh_token: string;
      user: UserSession;
    }>(
      "/api/v1/auth/demo-session",
      { method: "POST" },
      false,
      false
    );
    this.setTokens(data.access_token, data.refresh_token);
    return data.user;
  }

  async updateProfile(payload: { display_name?: string; timezone?: string }): Promise<UserSession> {
    return this.request<UserSession>("/api/v1/auth/me", {
      method: "PATCH",
      body: JSON.stringify(payload),
    });
  }

  async logout(): Promise<void> {
    try {
      await this.request(
        "/api/v1/auth/logout",
        {
          method: "POST",
          body: JSON.stringify(this.refreshToken ? { refresh_token: this.refreshToken } : {}),
        },
        false,
        false
      );
    } catch {
      // Clear local state even if backend token already expired
    } finally {
      this.setTokens(null, null);
    }
  }

  get<T>(path: string): Promise<T> {
    return this.request<T>(path, { method: "GET" });
  }

  post<T>(path: string, body?: unknown): Promise<T> {
    return this.request<T>(path, {
      method: "POST",
      body: body instanceof FormData ? body : body !== undefined ? JSON.stringify(body) : undefined,
    });
  }

  put<T>(path: string, body?: unknown): Promise<T> {
    return this.request<T>(path, {
      method: "PUT",
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  }

  patch<T>(path: string, body?: unknown): Promise<T> {
    return this.request<T>(path, {
      method: "PATCH",
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  }

  delete<T>(path: string): Promise<T> {
    return this.request<T>(path, { method: "DELETE" });
  }

  async fetchSseEvents(runId: string, cursor = 0): Promise<Array<Record<string, unknown>>> {
    const headers: Record<string, string> = {};
    if (this.accessToken) headers["Authorization"] = `Bearer ${this.accessToken}`;
    const res = await fetch(`/api/v1/runs/${runId}/events?cursor=${cursor}`, { headers, credentials: "include" });
    if (!res.ok) return [];
    const raw = await res.text();
    const events: Array<Record<string, unknown>> = [];
    for (const block of raw.split("\n\n")) {
      const dataLine = block
        .split("\n")
        .find((ln) => ln.startsWith("data: "));
      if (dataLine) {
        try {
          events.push(JSON.parse(dataLine.slice(6)));
        } catch {
          // ignore malformed SSE chunk
        }
      }
    }
    return events;
  }
}

export const api = new VasApiClient();
