import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiClientError, ApprovalRequiredError, VasApiClient, resolveApiUrl } from "../lib/api";
import { coreStateForOutcome, coreStateForRun } from "../lib/outcomes";

const user = {
  id: "user-1", tenant_id: "tenant-1", tenant_slug: "demo", email: "user@example.test",
  display_name: "Test User", role: "member", timezone: "UTC", proactive_enabled: true, memory_enabled: true,
};
const failure = (status: number, code = "token_expired") => Response.json({ error: { code, message: code } }, { status });
afterEach(() => { vi.unstubAllGlobals(); });

describe("API origin and response contracts", () => {
  it("uses the configured backend for JSON, uploads and run events", async () => {
    const client = new VasApiClient("https://backend.example.test/");
    const fetch = vi.fn(async (url: string) => url.includes("/events?")
      ? new Response('id: 1\ndata: {"seq":1,"event_type":"run.started"}\n\n', { headers: { "Content-Type": "text/event-stream" } })
      : Response.json(url.endsWith("/auth/session") ? { authenticated: true, user } : { id: "upload-1" }));
    vi.stubGlobal("fetch", fetch);
    expect((await client.restoreSession())?.id).toBe("user-1");
    const form = new FormData(); form.append("file", new Blob(["hello"]), "test.txt");
    await client.post("/api/v1/multimodal/upload", form);
    expect(await client.fetchSseEvents("run-1", 0)).toEqual([{ seq: 1, event_type: "run.started" }]);
    expect(fetch.mock.calls.map((call) => call[0])).toEqual([
      "https://backend.example.test/api/v1/auth/session",
      "https://backend.example.test/api/v1/multimodal/upload",
      "https://backend.example.test/api/v1/runs/run-1/events?cursor=0",
    ]);
    const init = (fetch.mock.calls[1] as unknown as [string, RequestInit])[1];
    expect(init.credentials).toBe("include");
    expect(new Headers(init.headers).has("Content-Type")).toBe(false);
  });

  it("rejects credential-bearing and unsafe backend URLs and absolute request targets", () => {
    expect(resolveApiUrl("/api/v1/tools", "http://127.0.0.1:8000")).toBe("http://127.0.0.1:8000/api/v1/tools");
    for (const base of ["https://user:secret@example.test", "http://remote.example.test", "https://example.test?token=secret", "javascript:alert(1)"]) {
      expect(() => resolveApiUrl("/api/v1/tools", base)).toThrow(ApiClientError);
    }
    expect(() => resolveApiUrl("//attacker.example.test/path")).toThrow(ApiClientError);
  });

  it("never restores an HTML fallback or malformed JSON object as a user", async () => {
    const client = new VasApiClient();
    vi.stubGlobal("fetch", vi.fn().mockResolvedValueOnce(new Response("<html>app</html>", { headers: { "Content-Type": "text/html" } }))
      .mockResolvedValueOnce(Response.json({ status: "ok" })));
    expect(await client.restoreSession()).toBeNull();
    expect(await client.restoreSession()).toBeNull();
    expect(client.getAccessToken()).toBeNull();
  });

  it("rejects malformed success JSON and surfaces typed pending approvals", async () => {
    const client = new VasApiClient();
    vi.stubGlobal("fetch", vi.fn()
      .mockResolvedValueOnce(new Response("{broken", { headers: { "Content-Type": "application/json" } }))
      .mockResolvedValueOnce(Response.json({ error: { code: "approval_required", message: "Review this action", details: { approval_id: "approval-1" } } }, { status: 202 })));
    await expect(client.get("/api/v1/tools")).rejects.toMatchObject({ code: "invalid_api_response" });
    await expect(client.post("/api/v1/tools/execute", {})).rejects.toMatchObject({
      name: "ApprovalRequiredError", state: "awaiting_approval", approvalId: "approval-1", status: 202,
    });
    expect(new ApprovalRequiredError({ code: "approval_required", message: "Review", details: { approval_id: "a" } })).toBeInstanceOf(ApiClientError);
  });
});

describe("Rotating sessions", () => {
  it("shares one refresh across three expired requests and routes refresh to the backend", async () => {
    const client = new VasApiClient("https://backend.example.test");
    client.setTokens("expired", "old-refresh");
    const expired = vi.fn(); client.setSessionExpiredListener(expired);
    let refreshes = 0;
    vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit) => {
      if (url.endsWith("/auth/refresh")) {
        refreshes++;
        expect(JSON.parse(String(init.body))).toEqual({ refresh_token: "old-refresh" });
        await Promise.resolve();
        return refreshes === 1 ? Response.json({ access_token: "fresh", refresh_token: "rotated" }) : failure(401, "refresh_invalid");
      }
      return new Headers(init.headers).get("Authorization") === "Bearer fresh" ? Response.json({ ok: true }) : failure(401);
    }));
    const results = await Promise.all([client.get("/api/v1/tools"), client.get("/api/v1/approvals"), client.get("/api/v1/runs")]);
    expect(results).toEqual([{ ok: true }, { ok: true }, { ok: true }]);
    expect(refreshes).toBe(1); expect(expired).not.toHaveBeenCalled(); expect(client.getAccessToken()).toBe("fresh");
  });

  it("does not log out on a transient refresh failure", async () => {
    const client = new VasApiClient(); client.setTokens("old", "refresh");
    const expired = vi.fn(); client.setSessionExpiredListener(expired);
    vi.stubGlobal("fetch", vi.fn(async (url: string) => url.endsWith("/refresh") ? failure(503, "temporarily_unavailable") : failure(401)));
    await expect(client.get("/api/v1/runs")).rejects.toMatchObject({ status: 503 });
    expect(client.getAccessToken()).toBe("old"); expect(expired).not.toHaveBeenCalled();
  });

  it("rejects malformed login response without installing tokens", async () => {
    const client = new VasApiClient();
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json({ access_token: "new", refresh_token: "new-refresh", user: { id: "only-id" } })));
    await expect(client.login("test@example.test", "password")).rejects.toMatchObject({ code: "invalid_api_response" });
    expect(client.getAccessToken()).toBeNull();
  });
});

describe("Honest workflow states", () => {
  it("does not label missing or unverified outcomes as verified or awaiting approval", () => {
    expect(coreStateForOutcome(undefined)).toBe("unverified");
    expect(coreStateForOutcome("unverified")).toBe("unverified");
    expect(coreStateForOutcome("blocked")).toBe("blocked");
    expect(coreStateForOutcome("failed")).toBe("failed");
    expect(coreStateForOutcome("uncertain")).toBe("uncertain");
    expect(coreStateForOutcome("awaiting_approval")).toBe("awaiting_approval");
    expect(coreStateForRun({ status: "done", outcome: "unverified" })).toBe("unverified");
    expect(coreStateForRun({ status: "running" })).toBe("executing_tools");
    expect(coreStateForRun({ status: "canceled", outcome: "verified" })).toBe("canceled");
  });
});
