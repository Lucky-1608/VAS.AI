import React, { useEffect, useRef, useState } from "react";
import { Play, ShieldCheck } from "lucide-react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { useVasStore } from "../stores/useVasStore";
import { coreStateForOutcome, coreStateForRun, isRunTerminal } from "../lib/outcomes";
import { api, ApiClientError, ApprovalRequiredError } from "../lib/api";
import { Panel, StatusBadge } from "../components/ErrorBoundary";
import { CoreState } from "../components/VasOrb";

interface SharedProps {
  onCoreState: (s: CoreState) => void;
  onRefreshApprovals: () => void;
  reducedMotion: boolean;
}

// =========================================================================
// Integration Hub (Real Tools, Dynamic Loop, MCP, REST, Inspector)
// =========================================================================
export const IntegrationHubWorkspace: React.FC<SharedProps> = ({ onCoreState, onRefreshApprovals }) => {
  const [catalog, setCatalog] = useState<Record<string, unknown> | null>(null);
  const [invocations, setInvocations] = useState<Array<Record<string, unknown>>>([]);
  const [loopPrompt, setLoopPrompt] = useState(
    "Check hackathon requirements document, lookup open tasks, and calculate budget 120 + 35 + 45."
  );
  const [loopResult, setLoopResult] = useState<Record<string, unknown> | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadAll = async () => {
    const [cat, inv] = await Promise.all([
      api.get<Record<string, unknown>>("/api/v1/tools"),
      api.get<Array<Record<string, unknown>>>("/api/v1/tools/invocations"),
    ]);
    setCatalog(cat);
    setInvocations(inv);
  };

  useEffect(() => {
    void loadAll().catch((err) => setError(err instanceof Error ? err.message : "Unable to load integrations."));
  }, []);

  const runDynamicLoop = async () => {
    if (loading) return;
    setError(null);
    setLoading(true);
    onCoreState("executing_tools");
    try {
      const res = await api.post<Record<string, unknown>>("/api/v1/tools/loop", {
        goal_prompt: loopPrompt,
      });
      setLoopResult(res);
      await loadAll();
      onRefreshApprovals();
      onCoreState(Array.isArray(res.pending_approvals) && res.pending_approvals.length ? "awaiting_approval" : res.is_fixture ? "unverified" : coreStateForOutcome(res.outcome || "unverified"));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Tool execution failed. Please retry.");
      onCoreState(err instanceof ApprovalRequiredError ? "awaiting_approval" : "failed");
      onRefreshApprovals();
    } finally {
      setLoading(false);
    }
  };

  const tools = (catalog?.tools as Array<Record<string, unknown>>) || [];

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <div className="border-b border-[#27292E] pb-4">
        <h1 className="text-lg font-medium tracking-tight text-[#F0F1F3]">Integrations & Tools</h1>
        <p className="mt-1 text-xs text-[#696E78]">
          Schema-validated local tools, MCP servers, and allowlisted REST operations behind the deterministic policy boundary.
        </p>
      </div>

      {error && <p role="alert" className="text-xs text-[#E27D83]">{error}</p>}
      {Array.isArray(loopResult?.pending_approvals) && loopResult.pending_approvals.length > 0 && <Link to="/app/trust" className="text-xs text-[#E1B36A] underline">Review pending actions in Trust & Approvals</Link>}
      <Panel
        title="Multi-Tool Execution Loop"
        subtitle="Dynamically select and invoke authorized tools with redacted argument tracing"
      >
        <div className="flex flex-col gap-2.5 sm:flex-row">
          <input
            value={loopPrompt}
            onChange={(e) => setLoopPrompt(e.target.value)}
            className="flex-1 rounded-md border border-[#27292E] bg-[#0B0C0E] px-3 py-2 text-xs text-[#F0F1F3]"
          />
          <button
            type="button"
            disabled={loading}
            onClick={() => void runDynamicLoop()}
            className="inline-flex items-center justify-center gap-1.5 rounded-md bg-[#F0F1F3] px-4 py-2 text-xs font-medium text-[#0B0C0E] transition-opacity hover:opacity-90 disabled:opacity-40"
          >
            <Play className="h-3.5 w-3.5" />
            {loading ? "Running..." : "Run tool loop"}
          </button>
        </div>
        {loopResult && (
          <div className="mt-3 rounded-md border border-[#70C69B]/30 bg-[#0B0C0E] p-3 text-xs">
            <p className="text-[#F0F1F3]">{String(loopResult.final_answer)}</p>
            <p className="mt-1.5 font-mono text-[11px] text-[#696E78]">
              Tools invoked: {((loopResult.tool_calls as Array<{ tool_name: string }>) || []).map((t) => t.tool_name).join(", ") || "none"}
            </p>
          </div>
        )}
      </Panel>

      <div className="grid gap-6 lg:grid-cols-2">
        <Panel title={`Registered Tools (${tools.length})`} subtitle="Actor-filtered schemas">
          <div className="divide-y divide-[#27292E]">
            {tools.map((t) => (
              <div key={String(t.name)} className="py-2.5 text-xs first:pt-0 last:pb-0">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono font-medium text-[#F0F1F3]">
                    {String(t.name)}
                    <span className="text-[#696E78]">@{String(t.version)}</span>
                  </span>
                  <StatusBadge value={String(t.side_effect_level)} />
                </div>
                <p className="mt-1 text-[#A0A4AD]">{String(t.description)}</p>
              </div>
            ))}
          </div>
        </Panel>

        <Panel title="MCP & REST Allowlists" subtitle="Explicit host allowlists and trust boundaries">
          <pre className="max-h-80 overflow-auto rounded-md border border-[#27292E] bg-[#0B0C0E] p-3 font-mono text-[11px] text-[#A0A4AD]">
            {JSON.stringify(
              {
                mcp_servers: catalog?.mcp_servers || [],
                rest_operations: catalog?.rest_operations || [],
              },
              null,
              2
            )}
          </pre>
        </Panel>
      </div>

      <Panel title="Recent Invocations" subtitle="Redacted tool call audit trail">
        {invocations.length === 0 ? (
          <p className="text-xs text-[#696E78]">No tool invocations recorded yet.</p>
        ) : (
          <div className="max-h-72 divide-y divide-[#27292E] overflow-y-auto text-xs">
            {invocations.slice(0, 15).map((inv) => (
              <div key={String(inv.id)} className="py-2.5 first:pt-0 last:pb-0">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-mono text-[#F0F1F3]">{String(inv.tool_name)}</span>
                  <div className="flex items-center gap-2.5">
                    <span className="font-mono text-[11px] text-[#696E78]">{String(inv.duration_ms)} ms</span>
                    <StatusBadge value={String(inv.risk_level)} />
                    <StatusBadge value={String(inv.outcome)} />
                  </div>
                </div>
                <p className="mt-1 truncate font-mono text-[11px] text-[#696E78]">
                  {JSON.stringify(inv.args)}
                </p>
              </div>
            ))}
          </div>
        )}
      </Panel>
    </div>
  );
};

// =========================================================================
// Trust & Approvals Center (Single-Use Approvals & Tamper-Evident Ledger)
// =========================================================================
export const TrustCenterWorkspace: React.FC<SharedProps> = ({ onRefreshApprovals, onCoreState }) => {
  const queryClient = useQueryClient();
  const [deciding, setDeciding] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [approvals, setApprovals] = useState<Array<Record<string, unknown>>>([]);
  const [evidence, setEvidence] = useState<Record<string, unknown> | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);
  const decisionLock = useRef(false);
  const [resumedRunId, setResumedRunId] = useState<string | null>(null);
  const resumedRun = useQuery<Record<string, unknown>>({
    queryKey: ["run", resumedRunId],
    queryFn: () => api.get(`/api/v1/runs/${encodeURIComponent(resumedRunId!)}`),
    enabled: Boolean(resumedRunId),
    refetchInterval: (query) => isRunTerminal(query.state.data?.status) ? false : 2000,
    refetchIntervalInBackground: false,
    retry: false,
  });
  useEffect(() => {
    if (resumedRun.data) onCoreState(coreStateForRun(resumedRun.data));
  }, [resumedRun.data, onCoreState]);

  const load = async () => {
    const [appList, ev] = await Promise.all([
      api.get<Array<Record<string, unknown>>>("/api/v1/approvals"),
      api.get<Record<string, unknown>>("/api/v1/evidence"),
    ]);
    setApprovals(appList);
    setEvidence(ev);
    onRefreshApprovals();
  };

  useEffect(() => {
    const refresh = () => {
      if (document.visibilityState !== "hidden") void load().catch((err) => setError(err instanceof Error ? err.message : "Unable to load approvals."));
    };
    refresh();
    const timer = window.setInterval(refresh, 10000);
    document.addEventListener("visibilitychange", refresh);
    return () => { window.clearInterval(timer); document.removeEventListener("visibilitychange", refresh); };
  }, []);

  const decide = async (id: string, approve: boolean) => {
    if (decisionLock.current) return;
    decisionLock.current = true;
    setDeciding(id);
    setError(null);
    setFeedback(null);
    setResumedRunId(null);
    try {
      const res = await api.post<Record<string, unknown>>(`/api/v1/approvals/${id}/decide`, {
        approve,
        execute: approve,
        execute_inline: false,
        reason: approve ? "Verified preview in Trust Center" : "Rejected by operator",
      });
      const linkedRun = approvals.find((approval) => approval.id === id)?.run_id;
      if (typeof linkedRun === "string") {
        setResumedRunId(linkedRun);
        useVasStore.getState().setActiveRunId(linkedRun);
      }
      const execution = res.execution as Record<string, unknown> | null;
      const outcome = execution?.outcome || res.outcome || res.resumed_run_status;
      setFeedback(`Decision: ${String(res.status)}. ${res.requires_execution === true ? "Approval recorded; this operation still requires its own execution workflow." : outcome ? `Execution: ${String(outcome)}.` : approve ? "No completed execution was reported; check the linked run." : "The action was rejected."}`);
      onCoreState(coreStateForOutcome(outcome || (approve ? "unverified" : "blocked")));
      await queryClient.invalidateQueries({ queryKey: ["run"] });
      await queryClient.invalidateQueries({ queryKey: ["system"] });
      await load();
    } catch (e) {
      setError(e instanceof ApiClientError ? e.message : "Approval decision failed. Please retry.");
      onCoreState("failed");
    } finally { decisionLock.current = false; setDeciding(null); }
  };

  const receipts = (evidence?.receipts as Array<Record<string, unknown>>) || [];

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-[#27292E] pb-4">
        <div>
          <h1 className="text-lg font-medium tracking-tight text-[#F0F1F3]">Trust & Approvals</h1>
          <p className="mt-1 text-xs text-[#696E78]">
            Single-use, SHA-256 payload-bound approvals and hash-chained execution receipts.
          </p>
        </div>
        {evidence && (
          <div className="inline-flex items-center gap-2 text-xs text-[#A0A4AD]">
            <ShieldCheck className="h-4 w-4 text-[#70C69B]" />
            <span>
              {evidence.chain_valid ? `Evidence chain verified (${String(evidence.chain_length)})` : "Chain integrity error"}
            </span>
          </div>
        )}
      </div>

      <Panel
        title="Approval Inbox"
        subtitle="Medium and high-risk actions pause until reviewed and consumed atomically"
      >
        {error && <p role="alert" className="mb-3 text-xs text-[#E27D83]">{error}</p>}
        {feedback && <div className="mb-3 space-y-1 text-xs text-[#A0A4AD]">
          <p role="status">{feedback}</p>
          <Link to="/app/personal" className="underline">View saved tasks</Link>
        </div>}
        {resumedRunId && <div className="mb-3 flex flex-wrap items-center gap-3 text-xs text-[#A0A4AD]">
          <Link to="/app" className="underline">Open run controls and timeline</Link>
          {resumedRun.data && <><StatusBadge value={String(resumedRun.data.status)} /><StatusBadge value={String(resumedRun.data.outcome || "unverified")} /></>}
          {resumedRun.error && <span role="alert">Run status could not be refreshed. Open the run to retry.</span>}
        </div>}
        {approvals.length === 0 ? (
          <p className="text-xs text-[#696E78]">No approval requests recorded yet.</p>
        ) : (
          <div className="divide-y divide-[#27292E] text-xs">
            {approvals.map((a) => (
              <div key={String(a.id)} className="py-4 first:pt-0 last:pb-0">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <span className="font-medium text-[#F0F1F3]">
                      {String(a.tool_name)}{" "}
                      <span className="font-mono text-[#696E78]">({String(a.target || "local")})</span>
                    </span>
                    {Boolean(a.requested_operation) && (
                      <p className="mt-0.5 text-[#A0A4AD]">{String(a.requested_operation)}</p>
                    )}
                  </div>
                  <div className="flex items-center gap-2.5">
                    <StatusBadge value={String(a.risk_level)} />
                    <StatusBadge value={String(a.status)} />
                  </div>
                </div>

                <div className="mt-2.5 grid gap-2 rounded-md border border-[#27292E] bg-[#0B0C0E] p-3 text-[11px] sm:grid-cols-3">
                  <div>
                    <span className="text-[#696E78]">Responsible agent: </span>
                    <span className="font-mono text-[#F0F1F3]">{String(a.responsible_agent || "specialist")}</span>
                  </div>
                  <div>
                    <span className="text-[#696E78]">Reversibility: </span>
                    <span className="font-mono text-[#F0F1F3]">{String(a.reversibility || "reversible")}</span>
                  </div>
                  <div>
                    <span className="text-[#696E78]">Required role: </span>
                    <span className="font-mono text-[#F0F1F3]">{String(a.required_role)}</span>
                  </div>
                  <div className="sm:col-span-3">
                    <span className="text-[#696E78]">Expected consequences: </span>
                    <span className="text-[#A0A4AD]">{String(a.expected_consequences || a.preview_text)}</span>
                  </div>
                  {Boolean(a.arguments) && (
                    <div className="sm:col-span-3">
                      <span className="text-[#696E78]">Redacted arguments: </span>
                      <code className="break-all font-mono text-[#81B4E8]">{JSON.stringify(a.arguments)}</code>
                    </div>
                  )}
                </div>

                <p className="mt-1.5 font-mono text-[10px] text-[#696E78]">
                  SHA-256 binding: {String(a.action_hash).slice(0, 24)}…
                </p>
                {a.status === "pending" && (
                  <div className="mt-3 flex gap-2">
                    <button
                      type="button"
                      disabled={deciding !== null}
                      onClick={() => void decide(String(a.id), true)}
                      className="rounded-md bg-[#70C69B] px-3 py-1.5 text-xs font-medium text-[#0B0C0E] transition-opacity hover:opacity-90"
                    >
                      {deciding === a.id ? "Applying decision…" : "Approve & execute"}
                    </button>
                    <button
                      type="button"
                      disabled={deciding !== null}
                      onClick={() => void decide(String(a.id), false)}
                      className="rounded-md border border-[#E27D83]/40 px-3 py-1.5 text-xs text-[#E27D83] hover:bg-[#E27D83]/10"
                    >
                      Reject
                    </button>
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </Panel>

      <Panel
        title={`Evidence Ledger (${receipts.length})`}
        subtitle={String(evidence?.trust_note || "Execution receipts and their recorded verification outcomes")}
      >
        {receipts.length === 0 ? (
          <p className="text-xs text-[#696E78]">No evidence receipts recorded yet.</p>
        ) : (
          <div className="max-h-72 divide-y divide-[#27292E] overflow-y-auto text-xs">
            {receipts.slice(0, 20).map((r) => (
              <div key={String(r.id)} className="flex flex-wrap items-center justify-between gap-2 py-2.5 first:pt-0 last:pb-0">
                <div>
                  <span className="font-mono text-[#F0F1F3]">{String(r.verification_method)}</span>
                  <p className="mt-0.5 font-mono text-[11px] text-[#696E78]">
                    receipt {String(r.receipt_hash).slice(0, 18)}… · action {String(r.action_hash).slice(0, 14)}…
                  </p>
                </div>
                <StatusBadge value={String(r.outcome)} />
              </div>
            ))}
          </div>
        )}
      </Panel>
    </div>
  );
};
