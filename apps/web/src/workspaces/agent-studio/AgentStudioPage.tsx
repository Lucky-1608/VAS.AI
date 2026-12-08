import React, { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Background, Controls, Edge, MarkerType, Node, ReactFlow } from "@xyflow/react";
import { GitBranch, Play, Search, Scale } from "lucide-react";
import { coreStateForOutcome } from "../../lib/outcomes";
import { api } from "../../lib/api";
import { useVasStore } from "../../stores/useVasStore";
import { StatusPill, SurfacePanel } from "../../components/ui/Primitives";

export const AgentStudioPage: React.FC = () => {
  const { setCoreState, setExecutionTelemetry } = useVasStore();
  const [categoryFilter, setCategoryFilter] = useState("ALL");
  const [kindFilter, setKindFilter] = useState("ALL");
  const [searchQuery, setSearchQuery] = useState("");
  const [goalPrompt, setGoalPrompt] = useState(
    "Analyze hackathon requirements document, check open persisted tasks, and compute budget total 120 + 35 + 45."
  );
  const [seedDefect, setSeedDefect] = useState(false);
  const [collabResult, setCollabResult] = useState<Record<string, unknown> | null>(null);
  const [baseline, setBaseline] = useState<Record<string, unknown> | null>(null);
  const [selectedNodeInfo, setSelectedNodeInfo] = useState<Record<string, unknown> | null>(null);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const { data: roster = [], isLoading } = useQuery({
    queryKey: ["agents", "roster"],
    queryFn: () => api.get<Array<Record<string, unknown>>>("/api/v1/agents/roster"),
  });

  const categories = useMemo(() => {
    const map = new Map<string, string>();
    for (const ag of roster) {
      const code = String(ag.category || "");
      const name = String(ag.category_name || code);
      if (code && !map.has(code)) map.set(code, name);
    }
    return Array.from(map.entries());
  }, [roster]);

  const filteredRoster = useMemo(
    () =>
      roster.filter((ag) => {
        if (categoryFilter !== "ALL" && String(ag.category) !== categoryFilter) return false;
        if (kindFilter !== "ALL" && String(ag.execution_kind) !== kindFilter) return false;
        if (searchQuery.trim()) {
          const q = searchQuery.toLowerCase();
          const hay = `${String(ag.display_name)} ${String(ag.purpose)} ${((ag.authorized_tools as string[]) || []).join(" ")}`.toLowerCase();
          if (!hay.includes(q)) return false;
        }
        return true;
      }),
    [roster, categoryFilter, kindFilter, searchQuery]
  );

  // Build spatial handoff graph strictly from executed agent_runs & handoffs
  const { nodes, edges } = useMemo(() => {
    if (!collabResult) return { nodes: [] as Node[], edges: [] as Edge[] };
    const runs = (collabResult.agent_runs as Array<Record<string, unknown>>) || [];
    const handoffs = (collabResult.handoffs as Array<Record<string, unknown>>) || [];

    const flowNodes: Node[] = [
      {
        id: "vas_brain",
        position: { x: 20, y: 110 },
        data: { label: "VAS Brain\nOrchestrator" },
        style: {
          background: "#17181B",
          color: "#F0F1F3",
          border: "1px solid #9B8AFB",
          borderRadius: 8,
          fontSize: 11,
          padding: 10,
          width: 145,
        },
      },
    ];

    runs.forEach((ar, idx) => {
      const verdict = ar.verdict ? `\n${String(ar.verdict)}` : "";
      flowNodes.push({
        id: `turn_${ar.turn_index}`,
        position: { x: 210 + idx * 190, y: idx % 2 === 0 ? 45 : 175 },
        data: {
          label: `Turn ${String(ar.turn_index)} · ${String(ar.agent_role)}${verdict}`,
          raw: ar,
        },
        style: {
          background: "#111214",
          color: "#F0F1F3",
          border: `1px solid ${
            ar.verdict === "revise" ? "#E1B36A" : ar.verdict === "accept" ? "#70C69B" : "#373A40"
          }`,
          borderRadius: 8,
          fontSize: 11,
          padding: 10,
          width: 165,
        },
      });
    });

    const flowEdges: Edge[] = [];
    if (runs.length > 0) {
      flowEdges.push({
        id: "e-brain-start",
        source: "vas_brain",
        target: `turn_${runs[0].turn_index}`,
        style: { stroke: "#9B8AFB" },
        markerEnd: { type: MarkerType.ArrowClosed, color: "#9B8AFB" },
      });
    }
    for (let i = 0; i < runs.length - 1; i++) {
      const h = handoffs[i];
      const isRevision = runs[i].verdict === "revise";
      const stroke = isRevision ? "#E1B36A" : "#696E78";
      flowEdges.push({
        id: `e-${i}`,
        source: `turn_${runs[i].turn_index}`,
        target: `turn_${runs[i + 1].turn_index}`,
        label: h ? `${String(h.from_role)} → ${String(h.to_role)}` : "handoff",
        animated: isRevision,
        style: { stroke },
        labelStyle: { fill: "#A0A4AD", fontSize: 10 },
        markerEnd: { type: MarkerType.ArrowClosed, color: stroke },
      });
    }
    return { nodes: flowNodes, edges: flowEdges };
  }, [collabResult]);

  const runCollab = async () => {
    if (running) return;
    setError(null);
    setRunning(true);
    setCoreState("collaborating");
    try {
      const res = await api.post<Record<string, unknown>>("/api/v1/agents/collaborate", {
        goal_prompt: goalPrompt,
        max_turns: 6,
        seed_draft_defect: seedDefect,
      });
      setCollabResult(res);
      setSelectedNodeInfo(null);
      setExecutionTelemetry({
        mode: "multi_agent",
        specialists: ["planner", "specialist", "reviewer"],
        verificationStatus: String(res.outcome || "unverified"),
        toolTraces: (res.tool_invocations as Array<{ tool_name: string; outcome: string }>) || [],
      });
      setCoreState(coreStateForOutcome(res.outcome));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Collaboration failed. Please retry.");
      setCoreState("failed");
    } finally {
      setRunning(false);
    }
  };

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <div className="border-b border-[#27292E] pb-4">
        <h1 className="text-lg font-medium tracking-tight text-[#F0F1F3]">Agent Studio</h1>
        <p className="mt-1 text-xs text-[#696E78]">
          Coordinate planning and tool execution, then inspect the deterministic reviewer checklist and specialist capabilities.
        </p>
      </div>

      {error && <p role="alert" className="text-xs text-[#E27D83]">{error}</p>}
      {collabResult && <p className="text-xs text-[#A0A4AD]">Provider: {String(collabResult.provider || "not reported")} · Model: {String(collabResult.model || "not reported")} {collabResult.is_fixture === true && <StatusPill value="fixture" />} {collabResult.degraded === true && <StatusPill value="degraded" />}</p>}
      {/* Collaboration runner */}
      <SurfacePanel
        title="Collaborative Execution"
        subtitle="Run bounded planning, execution, and evidence-checklist handoffs across specialist roles"
        action={collabResult && <StatusPill value={String(collabResult.outcome)} />}
      >
        <textarea
          rows={2}
          value={goalPrompt}
          onChange={(e) => setGoalPrompt(e.target.value)}
          className="w-full rounded-md border border-[#27292E] bg-[#0B0C0E] p-3 text-[13px] text-[#F0F1F3] focus:border-[#373A40]"
        />
        <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
          <label className="inline-flex cursor-pointer items-center gap-2 text-xs text-[#A0A4AD]">
            <input type="checkbox" checked={seedDefect} onChange={(e) => setSeedDefect(e.target.checked)} />
            <span>Include intentional omission to test reviewer critique loop</span>
          </label>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={running}
              onClick={async () => {
                setRunning(true);
                try {
                  setError(null);
                  setBaseline(await api.post<Record<string, unknown>>("/api/v1/agents/compare-baseline", { goal_prompt: goalPrompt }));
                } catch (err) {
                  setError(err instanceof Error ? err.message : "Baseline comparison failed.");
                  setCoreState("failed");
                } finally {
                  setRunning(false);
                }
              }}
              className="inline-flex items-center gap-1.5 rounded-md border border-[#27292E] bg-[#17181B] px-3 py-1.5 text-xs text-[#A0A4AD] transition-colors hover:border-[#373A40] hover:text-[#F0F1F3] disabled:opacity-40"
            >
              <Scale className="h-3.5 w-3.5" />
              Compare baseline
            </button>
            <button
              type="button"
              disabled={running}
              onClick={() => void runCollab()}
              className="inline-flex items-center gap-1.5 rounded-md bg-[#F0F1F3] px-3.5 py-1.5 text-xs font-medium text-[#0B0C0E] transition-opacity hover:opacity-90 disabled:opacity-40"
            >
              <Play className="h-3.5 w-3.5" />
              {running ? "Running..." : "Run collaboration"}
            </button>
          </div>
        </div>

        {/* Spatial handoff graph appears when a real execution exists */}
        {nodes.length > 0 && (
          <div className="mt-5 space-y-3 border-t border-[#27292E] pt-4">
            <div className="flex items-center justify-between text-xs text-[#696E78]">
              <span className="inline-flex items-center gap-1.5 text-[#A0A4AD]">
                <GitBranch className="h-3.5 w-3.5 text-[#9B8AFB]" />
                Execution handoff graph ({nodes.length - 1} turns) — click a node to inspect output
              </span>
            </div>
            <div className="h-72 w-full overflow-hidden rounded-md border border-[#27292E] bg-[#0B0C0E]">
              <ReactFlow
                nodes={nodes}
                edges={edges}
                fitView
                onNodeClick={(_ev, node) => {
                  const raw = (node.data as { raw?: Record<string, unknown> })?.raw;
                  if (raw) setSelectedNodeInfo(raw);
                }}
              >
                <Background color="#27292E" gap={20} />
                <Controls />
              </ReactFlow>
            </div>
            {selectedNodeInfo && (
              <div className="rounded-md border border-[#373A40] bg-[#0B0C0E] p-3.5 text-xs">
                <div className="flex items-center justify-between">
                  <span className="font-mono font-medium text-[#F0F1F3]">
                    Turn {String(selectedNodeInfo.turn_index)} · {String(selectedNodeInfo.agent_role)}
                  </span>
                  {Boolean(selectedNodeInfo.verdict) && <StatusPill value={String(selectedNodeInfo.verdict)} />}
                </div>
                <p className="mt-1.5 text-[#A0A4AD]">{String(selectedNodeInfo.summary)}</p>
                <pre className="mt-2 max-h-40 overflow-auto rounded bg-[#111214] p-2.5 font-mono text-[11px] text-[#A0A4AD]">
                  {JSON.stringify(selectedNodeInfo.output, null, 2)}
                </pre>
              </div>
            )}
          </div>
        )}
      </SurfacePanel>

      {baseline && (
        <SurfacePanel title="Baseline Comparison" subtitle={String(baseline.note || "")}>
          <pre className="overflow-auto rounded-md border border-[#27292E] bg-[#0B0C0E] p-3 font-mono text-xs text-[#A0A4AD]">
            {JSON.stringify(baseline, null, 2)}
          </pre>
        </SurfacePanel>
      )}

      {/* Clean, single-scroll Specialist Registry Table */}
      <SurfacePanel
        title={`Specialist Registry (${filteredRoster.length} of ${roster.length})`}
        subtitle="Active roles loaded from the runtime, distinguishing reasoning agents from deterministic software services"
        noPadding
        action={
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <div className="relative">
              <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-[#696E78]" />
              <input
                aria-label="Filter specialists"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Filter roles..."
                className="w-40 rounded-md border border-[#27292E] bg-[#0B0C0E] py-1.5 pl-8 pr-2.5 text-xs text-[#F0F1F3] placeholder:text-[#696E78]"
              />
            </div>
            <select
              aria-label="Filter category"
              value={categoryFilter}
              onChange={(e) => setCategoryFilter(e.target.value)}
              className="rounded-md border border-[#27292E] bg-[#0B0C0E] px-2.5 py-1.5 text-xs text-[#F0F1F3]"
            >
              <option value="ALL">All domains</option>
              {categories.map(([k, label]) => (
                <option key={k} value={k}>
                  {label}
                </option>
              ))}
            </select>
            <select
              aria-label="Filter execution kind"
              value={kindFilter}
              onChange={(e) => setKindFilter(e.target.value)}
              className="rounded-md border border-[#27292E] bg-[#0B0C0E] px-2.5 py-1.5 text-xs text-[#F0F1F3]"
            >
              <option value="ALL">All types</option>
              <option value="reasoning_agent">Reasoning agents</option>
              <option value="deterministic_service">Deterministic services</option>
            </select>
          </div>
        }
      >
        {isLoading ? (
          <div className="px-5 py-6 text-xs text-[#696E78]">Loading specialist registry...</div>
        ) : (
          <div className="divide-y divide-[#27292E]">
            {filteredRoster.map((ag) => {
              const catLabel = String(ag.category_name || ag.category || "");
              const tools = (ag.authorized_tools as string[]) || [];
              return (
                <div
                  key={String(ag.id)}
                  className="grid gap-2 px-5 py-3 text-xs transition-colors hover:bg-[#17181B]/60 sm:grid-cols-[200px_1fr_auto] sm:items-center"
                >
                  <div className="min-w-0">
                    <div className="truncate font-medium text-[#F0F1F3]">{String(ag.display_name)}</div>
                    <div className="mt-0.5 text-[11px] text-[#696E78]">{catLabel}</div>
                  </div>
                  <div className="min-w-0">
                    <p className="text-[#A0A4AD]">{String(ag.purpose)}</p>
                    <p className="mt-1 truncate font-mono text-[10px] text-[#696E78]">
                      {tools.length > 0 ? tools.join(", ") : "Internal service"} · {String(ag.token_budget)} tok
                    </p>
                  </div>
                  <div className="sm:justify-self-end">
                    <StatusPill value={String(ag.execution_kind)} />
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </SurfacePanel>
    </div>
  );
};

export default AgentStudioPage;
