import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { api } from "../lib/api";
import { useVasStore } from "../stores/useVasStore";
import { AppShell } from "../components/layout/AppShell";
import { CommandCenterPage } from "../workspaces/command-center/CommandCenterPage";
import { TrustCenterWorkspace } from "../workspaces/CoreWorkspaces";
import { MultimodalWorkspace } from "../workspaces/DomainWorkspacesB";

const queryClients: QueryClient[] = [];
const user = {
  id: "user-1", tenant_id: "tenant-1", tenant_slug: "test", email: "user@example.test",
  display_name: "Test User", role: "member" as const, timezone: "UTC", proactive_enabled: true, memory_enabled: true,
};
const plan = { goal: { id: "goal-1" }, plan: { version: 1, steps: [{ step_key: "calculate", title: "Calculate 224", agent_role: "specialist", tool_hint: "safe_calculator", tool_args: { expression: "16 * 14" }, risk_preview: "low", depends_on: [] }] } };
const initialRun = { id: "run-1", goal_id: "goal-1", plan_version: 1, status: "pending", outcome: "unverified", steps: [] };
const pendingApproval = { id: "approval-1", status: "pending", tool_name: "task_mutate", risk_level: "medium", required_role: "member", preview_text: "Create one task", action_hash: "sha256-test" };

function renderWorkspace(element: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
  queryClients.push(client);
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={["/app"]}>{element}</MemoryRouter></QueryClientProvider>);
  return client;
}

beforeEach(() => {
  api.setTokens(null, null);
  useVasStore.setState({ user, authInitialized: true, coreState: "idle", activeMode: null, activeSpecialists: [], verificationStatus: null, recentToolTraces: [], activeRunId: null, conversationId: null, turns: [], pendingApprovalsCount: 0, contextPanelOpen: false, reducedMotion: true, webglEnabled: false, sidebarCollapsed: false });
});
afterEach(() => {
  cleanup();
  queryClients.splice(0).forEach((client) => client.clear());
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("Conversation and asynchronous run workflows", () => {
  it("restores saved conversations through the canonical route and preserves provenance", async () => {
    const fetch = vi.fn(async (url: string) => {
      if (url === "/api/v1/brain/conversations") return Response.json([{ id: "conv-1", title: "Saved fixture result", last_mode: "conversational" }]);
      if (url === "/api/v1/brain/conversations/conv-1") return Response.json([{ id: "message-1", role: "assistant", content: "An explicitly unverified example", mode: "conversational", created_at: "2026-12-08T00:00:00Z", metadata: { verification_status: "unverified", provider: "fake", model: "fixture-v1", is_fixture: true, degraded: true } }]);
      if (url === "/api/v1/models/diagnostics") return Response.json({ active_provider: "fake", status_label: "Fixture", providers: [] });
      return Response.json([]);
    });
    vi.stubGlobal("fetch", fetch);
    renderWorkspace(<Routes><Route path="/app" element={<AppShell />}><Route index element={<CommandCenterPage />} /></Route></Routes>);
    fireEvent.click(await screen.findByRole("button", { name: "Saved fixture result" }));
    expect(await screen.findByText("An explicitly unverified example")).toBeInTheDocument();
    expect(fetch.mock.calls.some(([url]) => url === "/api/v1/brain/conversations/conv-1")).toBe(true);
    expect(fetch.mock.calls.some(([url]) => url.endsWith("/messages"))).toBe(false);
    expect(useVasStore.getState().turns[0]).toMatchObject({ verification_status: "unverified", provider: "fake", model: "fixture-v1", is_fixture: true, degraded: true });
    expect(screen.getByText(/Provider: fake/)).toBeInTheDocument();
  });

  it("starts one background run, exposes Stop while queued, and reflects cancellation", async () => {
    let run: Record<string, unknown> = { ...initialRun };
    let releaseStart!: (value: Response) => void;
    const startResponse = new Promise<Response>((resolve) => { releaseStart = resolve; });
    const fetch = vi.fn(async (url: string, init: RequestInit) => {
      if (url === "/api/v1/goals") return Response.json(plan);
      if (url.endsWith("/start")) return startResponse;
      if (url.endsWith("/cancel")) { run = { ...run, status: "canceled" }; return Response.json(run); }
      if (url === "/api/v1/runs/run-1") return Response.json(run);
      if (url.includes("/events?")) return new Response("", { headers: { "Content-Type": "text/event-stream" } });
      return Response.json([]);
    });
    vi.stubGlobal("fetch", fetch);
    renderWorkspace(<CommandCenterPage />);
    fireEvent.click(screen.getByTitle("Generate editable DAG plan"));
    const execute = await screen.findByRole("button", { name: "Execute plan" });
    await waitFor(() => expect(execute).toBeEnabled());
    fireEvent.click(execute);
    fireEvent.click(execute);
    expect(fetch.mock.calls.filter(([url]) => url.endsWith("/start"))).toHaveLength(1);
    const [, init] = fetch.mock.calls.find(([url]) => url.endsWith("/start"))!;
    expect(JSON.parse(String(init.body))).toMatchObject({ plan_version: 1, execute_inline: false, idempotency_key: expect.any(String) });
    await act(async () => { releaseStart(Response.json(run)); });
    const stop = await screen.findByRole("button", { name: "Stop" });
    expect(stop).toBeEnabled();
    expect(screen.getByText(/Waiting for the background worker/)).toBeInTheDocument();
    fireEvent.click(stop);
    await waitFor(() => expect(useVasStore.getState().coreState).toBe("canceled"));
    expect(stop).toBeDisabled();
    expect(fetch.mock.calls.filter(([url]) => url.endsWith("/cancel"))).toHaveLength(1);
  });

  it("keeps the same start idempotency key after a lost response and requires edited plans to be saved", async () => {
    let starts = 0;
    const fetch = vi.fn(async (url: string, init: RequestInit) => {
      if (url === "/api/v1/goals") return Response.json(plan);
      if (url.endsWith("/plan")) return Response.json({ ...plan.plan, version: 2 });
      if (url.endsWith("/start")) {
        starts++;
        if (starts === 1) throw new TypeError("Connection interrupted");
        return Response.json({ ...initialRun, plan_version: 2 });
      }
      if (url === "/api/v1/runs/run-1") return Response.json({ ...initialRun, plan_version: 2 });
      if (url.includes("/events?")) return new Response("", { headers: { "Content-Type": "text/event-stream" } });
      return Response.json([]);
    });
    vi.stubGlobal("fetch", fetch);
    renderWorkspace(<CommandCenterPage />);
    fireEvent.click(screen.getByTitle("Generate editable DAG plan"));
    const title = await screen.findByLabelText("Step 1 title");
    fireEvent.change(title, { target: { value: "An edited calculation" } });
    expect(screen.getByRole("button", { name: "Execute plan" })).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Save v2" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Execute plan" })).toBeEnabled());
    fireEvent.click(screen.getByRole("button", { name: "Execute plan" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Connection interrupted");
    fireEvent.click(screen.getByRole("button", { name: "Execute plan" }));
    await screen.findByRole("button", { name: "Stop" });
    const requests = fetch.mock.calls.filter(([url]) => url.endsWith("/start")).map(([, init]) => JSON.parse(String(init.body)));
    expect(requests).toHaveLength(2);
    expect(requests[0].idempotency_key).toBe(requests[1].idempotency_key);
    expect(requests[1].plan_version).toBe(2);
  });

  it("renders HTTP 202 as a pending action without adding a fabricated assistant response", async () => {
    vi.stubGlobal("fetch", vi.fn(async (url: string) => url.endsWith("/brain/interact")
      ? Response.json({ error: { code: "approval_required", message: "Review first", details: { approval_id: "approval-1" } } }, { status: 202 })
      : Response.json([])));
    renderWorkspace(<CommandCenterPage />);
    fireEvent.change(screen.getByLabelText("Universal VAS Command Composer"), { target: { value: "Create a task" } });
    fireEvent.click(screen.getByRole("button", { name: "Send message" }));
    expect(await screen.findByRole("link", { name: "Review in Trust & Approvals" })).toHaveAttribute("href", "/app/trust");
    expect(useVasStore.getState().coreState).toBe("awaiting_approval");
    expect(useVasStore.getState().turns.filter((turn) => turn.role === "assistant")).toHaveLength(0);
  });
});

describe("Approval continuation", () => {
  it.each([
    { response: { status: "approved", execution: { outcome: "unverified" }, outcome: "unverified", requires_execution: false }, expectedState: "unverified", expectedText: "Execution: unverified" },
    { response: { status: "approved", execution: null, resumed_run_status: "running", outcome: null, requires_execution: false }, expectedState: "executing_tools", expectedText: "Execution: running" },
  ])("requests background execution and reports $expectedText while refreshing run state", async ({ response, expectedState, expectedText }) => {
    let decided = false;
    const fetch = vi.fn(async (url: string, init: RequestInit) => {
      if (url.endsWith("/decide")) { decided = true; return Response.json(response); }
      if (url === "/api/v1/runs/run-1") return Response.json({ ...initialRun, status: "running" });
      if (url.endsWith("/approvals")) return Response.json(decided ? [] : [{ ...pendingApproval, run_id: "resumed_run_status" in response ? "run-1" : null }]);
      return Response.json({ chain_valid: true, chain_length: 0, receipts: [] });
    });
    vi.stubGlobal("fetch", fetch);
    const onCoreState = vi.fn();
    const client = renderWorkspace(<TrustCenterWorkspace onCoreState={onCoreState} onRefreshApprovals={vi.fn()} reducedMotion />);
    const invalidate = vi.spyOn(client, "invalidateQueries");
    fireEvent.click(await screen.findByRole("button", { name: "Approve & execute" }));
    expect(await screen.findByRole("status")).toHaveTextContent(expectedText);
    const [, init] = fetch.mock.calls.find(([url]) => url.endsWith("/decide"))!;
    expect(JSON.parse(String(init.body))).toMatchObject({ approve: true, execute: true, execute_inline: false });
    expect(onCoreState).toHaveBeenLastCalledWith(expectedState);
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["run"] });
    if ("resumed_run_status" in response) {
      expect(await screen.findByRole("link", { name: "Open run controls and timeline" })).toHaveAttribute("href", "/app");
      await waitFor(() => expect(fetch.mock.calls.some(([url]) => url === "/api/v1/runs/run-1")).toBe(true));
      expect(useVasStore.getState().activeRunId).toBe("run-1");
    }
  });

  it("does not describe approval-only operations as executed", async () => {
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      if (url.endsWith("/decide")) return Response.json({ status: "approved", execution: null, requires_execution: true });
      if (url.endsWith("/approvals")) return Response.json([pendingApproval]);
      return Response.json({ chain_valid: true, chain_length: 0, receipts: [] });
    }));
    const onCoreState = vi.fn();
    renderWorkspace(<TrustCenterWorkspace onCoreState={onCoreState} onRefreshApprovals={vi.fn()} reducedMotion />);
    fireEvent.click(await screen.findByRole("button", { name: "Approve & execute" }));
    expect(await screen.findByRole("status")).toHaveTextContent("still requires its own execution workflow");
    expect(onCoreState).toHaveBeenLastCalledWith("unverified");
  });
});


describe("Document and voice input honesty", () => {
  it("keeps absent budget and transcript empty instead of substituting demo values", async () => {
    const fetch = vi.fn(async (url: string, init: RequestInit) => {
      if (url.endsWith("/upload")) return Response.json({ id: "artifact-1", filename: "notes.txt", modality: "document", content_hash: "hash", structured_intent: { goal_title: "Read these notes", budget_numbers: [] } });
      return Response.json({ summary: "Confirmed with no budget", tools_executed: [], outcome: "unverified" });
    });
    vi.stubGlobal("fetch", fetch);
    renderWorkspace(<MultimodalWorkspace user={user} onCoreState={vi.fn()} onRefreshApprovals={vi.fn()} />);
    expect(screen.getByLabelText("Optional upload instruction")).toHaveValue("");
    fireEvent.change(screen.getByLabelText("Upload PDF / Image / Markdown"), { target: { files: [new File(["Project notes without a budget"], "notes.txt", { type: "text/plain" })] } });
    const budget = await screen.findByPlaceholderText("Budget figures (comma-separated)");
    expect(budget).toHaveValue("");
    const upload = fetch.mock.calls.find(([url]) => url.endsWith("/upload"))!;
    expect((upload[1].body as FormData).get("transcript_override")).toBe("");
    fireEvent.click(screen.getByRole("button", { name: "Confirm & run tools" }));
    expect(await screen.findByText("Confirmed with no budget")).toBeInTheDocument();
    const confirm = fetch.mock.calls.find(([url]) => url.endsWith("/confirm"))!;
    expect(JSON.parse(String(confirm[1].body)).corrected_intent.budget_numbers).toEqual([]);
  });

  it("stops browser speech capture and aborts it when the workspace is closed", async () => {
    const recognition = {
      start: vi.fn(() => recognition.onstart?.()), stop: vi.fn(), abort: vi.fn(),
      onstart: null as (() => void) | null, onend: null as (() => void) | null,
      onerror: null as (() => void) | null, onresult: null as ((event: any) => void) | null, lang: "",
    };
    vi.stubGlobal("SpeechRecognition", function () { return recognition; });
    renderWorkspace(<MultimodalWorkspace user={user} onCoreState={vi.fn()} onRefreshApprovals={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "Start voice input" }));
    expect(recognition.start).toHaveBeenCalledOnce();
    act(() => recognition.onresult?.({ results: [[{ transcript: "New spoken instruction" }]] }));
    expect(screen.getByLabelText("Optional upload instruction")).toHaveValue("New spoken instruction");
    fireEvent.click(screen.getByRole("button", { name: "Stop voice input" }));
    expect(recognition.stop).toHaveBeenCalledOnce();
    cleanup();
    expect(recognition.abort).toHaveBeenCalledOnce();
  });
});
