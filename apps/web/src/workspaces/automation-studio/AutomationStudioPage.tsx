import React, { useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Background, Controls, Edge, MarkerType, Node, ReactFlow } from "@xyflow/react";
import { api } from "../../lib/api";
import { useVasStore } from "../../stores/useVasStore";
import { StatusPill, SurfacePanel } from "../../components/ui/Primitives";

export const AutomationStudioPage: React.FC = () => {
  const queryClient = useQueryClient();
  const { user } = useVasStore();
  const [activeTrigger, setActiveTrigger] = useState<"onboarding" | "invoice">("onboarding");
  const [clientName, setClientName] = useState("Elena Vance");
  const [clientEmail, setClientEmail] = useState("elena@northstar.example");
  const [company, setCompany] = useState("Northstar Studio");
  const [scope, setScope] = useState("Build an internal AI agent onboarding and document workflow portal.");
  const [budget, setBudget] = useState("18000");
  const [invoiceText, setInvoiceText] = useState(
    "Vendor: CloudCore Labs\nInvoice #INV-2026-99\nAmount: $14,500.00\nDue: 2026-12-25"
  );
  const [invoiceResult, setInvoiceResult] = useState<Record<string, unknown> | null>(null);
  const [msg, setMsg] = useState<string | null>(null);

  const { data: dashboard } = useQuery({
    queryKey: ["automation", "dashboard"],
    queryFn: () => api.get<Record<string, unknown>>("/api/v1/automation/dashboard"),
  });

  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: ["automation", "dashboard"] });
    void queryClient.invalidateQueries({ queryKey: ["approvals"] });
  };

  // Visual workflow graph built directly from persisted WorkflowDefinition steps
  const { wfNodes, wfEdges } = useMemo(() => {
    const defs = (dashboard?.definitions as Array<{ steps?: Array<{ id: string; label: string; type: string }> }>) || [];
    const steps = defs[0]?.steps || [];
    const nodes: Node[] = steps.map((s, idx) => ({
      id: s.id,
      position: { x: 20 + idx * 190, y: 55 },
      data: { label: `${s.label}\n${s.type.replace(/_/g, " ")}` },
      style: {
        background: "#111214",
        color: "#F0F1F3",
        border: `1px solid ${s.type === "manager_approval" ? "#E1B36A" : "#373A40"}`,
        borderRadius: 8,
        fontSize: 11,
        padding: 10,
        width: 165,
      },
    }));
    const edges: Edge[] = steps.slice(0, -1).map((s, idx) => ({
      id: `wf-e-${idx}`,
      source: s.id,
      target: steps[idx + 1].id,
      style: { stroke: "#696E78" },
      markerEnd: { type: MarkerType.ArrowClosed, color: "#696E78" },
    }));
    return { wfNodes: nodes, wfEdges: edges };
  }, [dashboard]);

  const counts = (dashboard?.counts as Record<string, number>) || {};
  const runs = (dashboard?.runs as Array<Record<string, unknown>>) || [];

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-[#27292E] pb-4">
        <div>
          <h1 className="text-lg font-medium tracking-tight text-[#F0F1F3]">Automation</h1>
          <p className="mt-1 text-xs text-[#696E78]">
            Allowlisted business workflows with idempotency keys and human-in-the-loop approval checkpoints.
          </p>
        </div>
        {/* Slim inline status counts */}
        <div className="flex flex-wrap items-center gap-4 text-xs">
          {[
            { key: "processed", label: "Processed" },
            { key: "awaiting_approval", label: "Pending" },
            { key: "escalated", label: "Escalated" },
            { key: "total", label: "Total" },
          ].map((item) => (
            <div key={item.key} className="flex items-baseline gap-1.5">
              <span className="text-[#696E78]">{item.label}</span>
              <span className="font-mono text-sm font-medium text-[#F0F1F3]">{counts[item.key] ?? 0}</span>
            </div>
          ))}
        </div>
      </div>

      {/* Spatial Workflow Blueprint */}
      <SurfacePanel
        title="Workflow Blueprint"
        subtitle="Versioned step graph loaded from the database"
      >
        <div className="h-44 w-full overflow-hidden rounded-md border border-[#27292E] bg-[#0B0C0E]">
          <ReactFlow nodes={wfNodes} edges={wfEdges} fitView>
            <Background color="#27292E" gap={20} />
            <Controls />
          </ReactFlow>
        </div>
      </SurfacePanel>

      {/* Tabbed Workflow Triggers */}
      <SurfacePanel
        title="Run Workflow"
        subtitle="Trigger an idempotent onboarding intake or invoice validation check"
        action={
          <div className="flex items-center gap-1 rounded-md border border-[#27292E] bg-[#0B0C0E] p-0.5 text-xs">
            <button
              type="button"
              onClick={() => setActiveTrigger("onboarding")}
              className={`rounded px-2.5 py-1 transition-colors ${
                activeTrigger === "onboarding" ? "bg-[#202126] text-[#F0F1F3]" : "text-[#696E78] hover:text-[#A0A4AD]"
              }`}
            >
              Client Onboarding
            </button>
            <button
              type="button"
              onClick={() => setActiveTrigger("invoice")}
              className={`rounded px-2.5 py-1 transition-colors ${
                activeTrigger === "invoice" ? "bg-[#202126] text-[#F0F1F3]" : "text-[#696E78] hover:text-[#A0A4AD]"
              }`}
            >
              Invoice Validation
            </button>
          </div>
        }
      >
        {activeTrigger === "onboarding" ? (
          <div className="space-y-3">
            <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
              <input value={clientName} onChange={(e) => setClientName(e.target.value)} placeholder="Client name" className="rounded-md border border-[#27292E] bg-[#0B0C0E] px-3 py-2 text-xs text-[#F0F1F3]" />
              <input value={clientEmail} onChange={(e) => setClientEmail(e.target.value)} placeholder="Client email" className="rounded-md border border-[#27292E] bg-[#0B0C0E] px-3 py-2 text-xs text-[#F0F1F3]" />
              <input value={company} onChange={(e) => setCompany(e.target.value)} placeholder="Company" className="rounded-md border border-[#27292E] bg-[#0B0C0E] px-3 py-2 text-xs text-[#F0F1F3]" />
              <input value={budget} onChange={(e) => setBudget(e.target.value)} placeholder="Budget USD" className="rounded-md border border-[#27292E] bg-[#0B0C0E] px-3 py-2 font-mono text-xs text-[#F0F1F3]" />
            </div>
            <textarea rows={2} value={scope} onChange={(e) => setScope(e.target.value)} className="w-full rounded-md border border-[#27292E] bg-[#0B0C0E] p-2.5 text-xs text-[#F0F1F3]" />
            <div className="flex flex-wrap items-center justify-between gap-3">
              {msg ? <p className="text-xs text-[#70C69B]">{msg}</p> : <span />}
              <button
                type="button"
                onClick={async () => {
                  const res = await api.post<Record<string, unknown>>("/api/v1/automation/enquiries", {
                    workflow_slug: "agency-client-onboarding",
                    idempotency_key: `ui-enq-${Date.now()}`,
                    client_name: clientName,
                    client_email: clientEmail,
                    company,
                    project_scope: scope,
                    budget_usd: budget ? Number(budget) : null,
                  });
                  setMsg(`Workflow '${String(res.status)}': ${String(res.decision_reason)}`);
                  refresh();
                }}
                className="rounded-md bg-[#F0F1F3] px-3.5 py-1.5 text-xs font-medium text-[#0B0C0E] transition-opacity hover:opacity-90"
              >
                Trigger onboarding
              </button>
            </div>
          </div>
        ) : (
          <div className="space-y-3">
            <textarea
              rows={4}
              value={invoiceText}
              onChange={(e) => setInvoiceText(e.target.value)}
              className="w-full rounded-md border border-[#27292E] bg-[#0B0C0E] p-2.5 font-mono text-xs text-[#F0F1F3]"
            />
            <div className="flex flex-wrap items-center justify-between gap-3">
              <span className="text-xs text-[#696E78]">
                Checks $10,000 PO cap and routes discrepancies for manager approval (never auto-pays).
              </span>
              <button
                type="button"
                onClick={async () => {
                  const res = await api.post<Record<string, unknown>>("/api/v1/automation/invoices", {
                    idempotency_key: `ui-inv-${Date.now()}`,
                    raw_text: invoiceText,
                    authorized_po_limit_usd: 10000,
                  });
                  setInvoiceResult(res);
                  refresh();
                }}
                className="rounded-md bg-[#F0F1F3] px-3.5 py-1.5 text-xs font-medium text-[#0B0C0E] transition-opacity hover:opacity-90"
              >
                Validate invoice
              </button>
            </div>
            {invoiceResult && (
              <div className="flex items-center justify-between rounded-md border border-[#E1B36A]/30 bg-[#0B0C0E] px-3.5 py-2.5 text-xs">
                <span className="text-[#F0F1F3]">{String(invoiceResult.decision_reason)}</span>
                <StatusPill value={String(invoiceResult.status)} />
              </div>
            )}
          </div>
        )}
      </SurfacePanel>

      {/* Execution History Table */}
      <SurfacePanel
        title={`Execution History (${runs.length})`}
        subtitle={`Active role: ${user?.role || "member"}`}
        noPadding
      >
        {runs.length === 0 ? (
          <div className="px-5 py-6 text-xs text-[#696E78]">No workflow runs recorded yet.</div>
        ) : (
          <div className="divide-y divide-[#27292E] text-xs">
            {runs.map((r) => (
              <div key={String(r.id)} className="flex flex-wrap items-center justify-between gap-3 px-5 py-3">
                <div className="min-w-0 flex-1">
                  <div className="font-mono text-[12px] text-[#F0F1F3]">{String(r.idempotency_key)}</div>
                  <p className="mt-0.5 text-[#A0A4AD]">{String(r.decision_reason)}</p>
                </div>
                <div className="flex items-center gap-2.5">
                  <StatusPill value={String(r.status)} />
                  {r.status === "awaiting_approval" && (user?.role === "manager" || user?.role === "admin") && (
                    <div className="flex gap-1.5">
                      <button
                        type="button"
                        onClick={async () => {
                          await api.post(`/api/v1/automation/runs/${r.id}/decide`, { approve: true, reason: "Approved by manager" });
                          refresh();
                        }}
                        className="rounded-md bg-[#70C69B] px-2.5 py-1 text-xs font-medium text-[#0B0C0E]"
                      >
                        Approve
                      </button>
                      <button
                        type="button"
                        onClick={async () => {
                          await api.post(`/api/v1/automation/runs/${r.id}/decide`, { approve: false, reason: "Rejected by manager" });
                          refresh();
                        }}
                        className="rounded-md border border-[#E27D83]/40 px-2.5 py-1 text-xs text-[#E27D83]"
                      >
                        Reject
                      </button>
                    </div>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </SurfacePanel>
    </div>
  );
};

export default AutomationStudioPage;
