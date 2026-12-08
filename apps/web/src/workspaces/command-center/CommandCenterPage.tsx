import React, { useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { motion } from "motion/react";
import {
  ArrowUp,
  ChevronDown,
  ChevronRight,
  Copy,
  Download,
  Mic,
  Paperclip,
  Play,
  RotateCcw,
  Square,
  Workflow,
  X,
} from "lucide-react";
import { api, ApprovalRequiredError } from "../../lib/api";
import { coreStateForOutcome, coreStateForRun, isRunTerminal } from "../../lib/outcomes";
import { useVasStore } from "../../stores/useVasStore";
import { VasIntelligenceCore } from "../../components/intelligence-core/VasIntelligenceCore";
import { StatusPill } from "../../components/ui/Primitives";

const SUGGESTED_PROMPTS = [
  {
    label: "Plan our hackathon deliverables, tasks, and budget",
    prompt: "Prepare hackathon plan from uploaded requirements, tasks, and budget 120 + 35 + 45",
  },
  {
    label: "Compare Llama 3.1 8B VRAM & context limits across sources",
    prompt: "Research and compare Llama 3.1 8B VRAM citations",
  },
  {
    label: "Analyze agency revenue by region and check anomalies",
    prompt: "Show total revenue_usd by region from our sales metrics dataset",
  },
];

function getTimeGreeting(): string {
  const h = new Date().getHours();
  if (h < 5) return "Working late.";
  if (h < 12) return "Good morning.";
  if (h < 18) return "Good afternoon.";
  return "Good evening.";
}

const renderInlineMarkdown = (text: string): React.ReactNode => {
  const tokens = text.split(/(`[^`]+`|\*\*[^*]+\*\*)/g);
  return tokens.map((part, idx) => {
    if (part.startsWith("`") && part.endsWith("`")) {
      return (
        <code
          key={idx}
          className="rounded border border-[#27292E] bg-[#17181B] px-1.5 py-0.5 font-mono text-[12px] text-[#F0F1F3]"
        >
          {part.slice(1, -1)}
        </code>
      );
    }
    if (part.startsWith("**") && part.endsWith("**")) {
      return (
        <strong key={idx} className="font-semibold text-[#F0F1F3]">
          {part.slice(2, -2)}
        </strong>
      );
    }
    return <React.Fragment key={idx}>{part}</React.Fragment>;
  });
};

export const CommandCenterPage: React.FC = () => {
  const queryClient = useQueryClient();
  const {
    coreState,
    setCoreState,
    activeSpecialists,
    setExecutionTelemetry,
    activeRunId,
    setActiveRunId,
    conversationId,
    turns,
    setConversation,
    appendTurn,
    audioLevel,
    reducedMotion,
    webglEnabled,
  } = useVasStore();

  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [attachmentNote, setAttachmentNote] = useState<string | null>(null);
  const [expandedEvidence, setExpandedEvidence] = useState<Record<string, boolean>>({});

  // Contextual Artifact / Editable DAG Split-View Drawer
  const [artifactPane, setArtifactPane] = useState<"none" | "dag" | "artifact">("none");
  const [activeArtifact, setActiveArtifact] = useState<{ title: string; data: unknown } | null>(null);
  const [goalId, setGoalId] = useState<string | null>(null);
  const [planVersion, setPlanVersion] = useState<number>(1);
  const [planSteps, setPlanSteps] = useState<Array<Record<string, unknown>>>([]);
  const [planProvenance, setPlanProvenance] = useState<Record<string, unknown> | null>(null);
  const [activeRun, setActiveRun] = useState<Record<string, unknown> | null>(null);
  const [sseEvents, setSseEvents] = useState<Array<Record<string, unknown>>>([]);
  const [startingRun, setStartingRun] = useState(false);
  const [generatingPlan, setGeneratingPlan] = useState(false);
  const [savingPlan, setSavingPlan] = useState(false);
  const [planDirty, setPlanDirty] = useState(false);
  const planLock = useRef(false);
  const [stoppingRun, setStoppingRun] = useState(false);
  const [pendingApproval, setPendingApproval] = useState<string | null>(null);
  const startLock = useRef(false);
  const startAttempt = useRef<{ goal: string; version: number; key: string; confirmed: boolean } | null>(null);
  const eventCursor = useRef(0);
  const activeRunQuery = useQuery<Record<string, unknown>>({
    queryKey: ["run", activeRunId],
    queryFn: () => api.get(`/api/v1/runs/${encodeURIComponent(activeRunId!)}`),
    enabled: Boolean(activeRunId),
    refetchInterval: (query) => isRunTerminal(query.state.data?.status) ? false : 2000,
    refetchIntervalInBackground: false,
    retry: false,
  });

  useEffect(() => {
    eventCursor.current = 0;
    setSseEvents([]);
  }, [activeRunId]);

  useEffect(() => {
    const run = activeRunQuery.data;
    if (!run) return;
    setActiveRun(run);
    setGoalId(String(run.goal_id));
    setPlanVersion(Number(run.plan_version));
    setArtifactPane("dag");
    setCoreState(coreStateForRun(run));
    let current = true;
    void api.fetchSseEvents(String(run.id), eventCursor.current).then((events) => {
      if (!current) return;
      if (events.length) eventCursor.current = Math.max(eventCursor.current, ...events.map((e) => Number(e.seq) || 0));
      setSseEvents((previous) => Array.from(new Map([...previous, ...events].map((event) => [event.seq, event])).values()));
    }).catch((err) => { if (current) setError(err instanceof Error ? err.message : "Unable to load run events."); });
    return () => { current = false; };
  }, [activeRunQuery.data, setCoreState]);

  useEffect(() => {
    if (activeRunQuery.error) setError(activeRunQuery.error instanceof Error ? activeRunQuery.error.message : "Run status unavailable. Retry or check the worker.");
  }, [activeRunQuery.error]);

  // Recover an in-flight run after a reload; do not invent local progress.
  useEffect(() => {
    if (activeRunId) return;
    let current = true;
    void api.get<Array<Record<string, unknown>>>("/api/v1/runs").then((runs) => {
      const pending = runs.find((run) => !isRunTerminal(run.status));
      if (current && pending) setActiveRunId(String(pending.id));
    }).catch(() => { /* Main commands still surface their own errors. */ });
    return () => { current = false; };
  }, [activeRunId, setActiveRunId]);

  const runInProgress = Boolean(activeRun && !isRunTerminal(activeRun.status));

  const isIdle = turns.length === 0 && artifactPane === "none" && !activeRun;

  const refreshShared = () => {
    void queryClient.invalidateQueries({ queryKey: ["approvals"] });
    void queryClient.invalidateQueries({ queryKey: ["brain", "conversations"] });
  };

  const handleSend = async (overridePrompt?: string) => {
    const message = (overridePrompt ?? input).trim();
    if (!message || sending) return;

    setInput("");
    setError(null);
    setPendingApproval(null);
    setSending(true);
    setCoreState("understanding");

    appendTurn({
      id: `user-${Date.now()}`,
      role: "user",
      content: message,
      timestamp: new Date().toISOString(),
    });

    try {
      const res = await api.post<Record<string, unknown>>("/api/v1/brain/interact", {
        message,
        conversation_id: conversationId,
      });

      if (typeof res.conversation_id !== "string" || typeof res.reply !== "string") throw new Error("The server returned an incomplete conversation response.");
      setConversation(res.conversation_id);
      const specialists = (res.selected_specialists as string[]) || [];
      const traces = (res.tool_traces as Array<{ tool_name: string; outcome: string; duration_ms?: number }>) || [];
      const verification = String(res.verification_status || "unverified");
      const mode = String(res.mode || "conversational");
      const artifacts = (res.artifacts as Record<string, unknown>) || {};

      setExecutionTelemetry({
        mode,
        specialists,
        verificationStatus: verification,
        toolTraces: traces,
      });

      appendTurn({
        id: `vas-${Date.now()}`,
        role: "assistant",
        content: String(res.reply || ""),
        mode,
        specialists,
        verification_status: verification,
        tool_traces: traces,
        artifacts,
        provider: typeof res.provider === "string" ? res.provider : undefined,
        model: typeof res.model === "string" ? res.model : undefined,
        is_fixture: res.is_fixture === true,
        degraded: res.degraded === true,
        timestamp: new Date().toISOString(),
      });

      // Automatically surface contextual artifact pane when structured output exists
      if (artifacts.report || artifacts.analytics_run || artifacts.workflow_run || artifacts.briefing) {
        setActiveArtifact({
          title: artifacts.report
            ? "Research Report"
            : artifacts.analytics_run
              ? "Query & Data Output"
              : artifacts.workflow_run
                ? "Workflow Output"
                : "Personal Briefing",
          data: artifacts.report || artifacts.analytics_run || artifacts.workflow_run || artifacts.briefing,
        });
        setArtifactPane("artifact");
      }

      setCoreState(coreStateForOutcome(verification));
      refreshShared();
    } catch (e) {
      setInput(message);
      if (e instanceof ApprovalRequiredError) {
        setPendingApproval(e.approvalId);
        setCoreState("awaiting_approval");
        refreshShared();
      } else {
        setError(e instanceof Error ? e.message : "VAS request failed");
        setCoreState("failed");
      }
    } finally {
      setSending(false);
    }
  };

  const handleAttachFile = async (file: File) => {
    setError(null);
    setCoreState("executing_tools");
    try {
      const fd = new FormData();
      fd.append("file", file);
      fd.append("transcript_override", input);
      fd.append("cloud_consent", "false");
      const res = await api.post<Record<string, unknown>>("/api/v1/multimodal/upload", fd);
      setAttachmentNote(`Attached ${file.name} (${String(res.modality)})`);
      setCoreState("completed");
    } catch (e) {
      setError(e instanceof Error ? e.message : "File rejected by upload policy");
      setCoreState("error");
    }
  };

  const handleOpenPlanEditor = async () => {
    if (planLock.current) return;
    if (startingRun || runInProgress) { setError("Finish or stop the active run before creating another plan."); return; }
    const promptText =
      input.trim() ||
      "Read uploaded hackathon requirements, inspect open tasks, calculate total budget (120 + 35 + 45), and verify completeness.";
    planLock.current = true;
    setGeneratingPlan(true);
    setArtifactPane("dag");
    setError(null);
    setCoreState("planning");
    try {
      const res = await api.post<{
        goal: { id: string };
        plan: { version: number; steps: Array<Record<string, unknown>> } & Record<string, unknown>;
      }>("/api/v1/goals", {
        title: promptText.slice(0, 80),
        prompt: promptText,
        domain: "autonomous",
      });
      setGoalId(res.goal.id);
      setPlanVersion(res.plan.version);
      setPlanSteps(res.plan.steps);
      setPlanProvenance(res.plan);
      setPlanDirty(false);
      setActiveRun(null);
      setActiveRunId(null);
      setSseEvents([]);
      setCoreState("idle");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Unable to generate plan");
      setCoreState("failed");
    } finally { planLock.current = false; setGeneratingPlan(false); }
  };

  const savePlan = async () => {
    if (!goalId || planLock.current || startLock.current || runInProgress) return;
    planLock.current = true;
    setSavingPlan(true);
    setError(null);
    try {
      const res = await api.put<{ version: number; steps: Array<Record<string, unknown>> } & Record<string, unknown>>(
        `/api/v1/goals/${encodeURIComponent(goalId)}/plan`,
        { summary: `Edited v${planVersion + 1}`, steps: planSteps }
      );
      setPlanVersion(res.version);
      setPlanSteps(res.steps);
      setPlanProvenance(res);
      setPlanDirty(false);
    } catch (err) { setError(err instanceof Error ? err.message : "Unable to save this plan."); }
    finally { planLock.current = false; setSavingPlan(false); }
  };

  const startRun = async (targetGoalId: string, version: number) => {
    if (startLock.current || planLock.current || runInProgress) return;
    if (planDirty) { setError("Save your plan changes before executing."); return; }
    startLock.current = true;
    if (!startAttempt.current || startAttempt.current.goal !== targetGoalId || startAttempt.current.version !== version || startAttempt.current.confirmed) {
      startAttempt.current = { goal: targetGoalId, version, key: crypto.randomUUID(), confirmed: false };
    }
    setStartingRun(true);
    setError(null);
    setCoreState("planning");
    try {
      const run = await api.post<Record<string, unknown>>(`/api/v1/goals/${encodeURIComponent(targetGoalId)}/start`, {
        plan_version: version,
        execute_inline: false,
        idempotency_key: startAttempt.current.key,
      });
      if (typeof run.id !== "string") throw new Error("The server did not return a run ID.");
      startAttempt.current.confirmed = true;
      setActiveRun(run);
      setActiveRunId(run.id);
      setCoreState(coreStateForRun(run));
      refreshShared();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Plan execution failed");
      setCoreState("failed");
    } finally {
      startLock.current = false;
      setStartingRun(false);
    }
  };

  const handleStartDag = async () => {
    if (goalId) await startRun(goalId, planVersion);
  };

  const stopRun = async () => {
    if (!activeRun || stoppingRun) return;
    setStoppingRun(true);
    setError(null);
    try {
      await api.post(`/api/v1/runs/${encodeURIComponent(String(activeRun.id))}/cancel`);
      await queryClient.invalidateQueries({ queryKey: ["run", activeRunId] });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to stop this run.");
    } finally { setStoppingRun(false); }
  };

  const handleExport = () => {
    const md = turns
      .map((t) => `## ${t.role === "user" ? "User" : "VAS"}\n\n${t.content}\n${t.role === "assistant" ? `\nStatus: ${t.verification_status || "unverified"}; provider: ${t.provider || "not reported"}; model: ${t.model || "not reported"}; fixture: ${t.is_fixture ? "yes" : "no"}; degraded: ${t.degraded ? "yes" : "no"}\n` : ""}`)
      .join("\n---\n\n");
    const blob = new Blob([md], { type: "text/markdown" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `vas-conversation-${(conversationId || "session").slice(0, 8)}.md`;
    a.click();
    URL.revokeObjectURL(url);
  };

  // Refined vas-frontend composer with keyboard hint, attachments, voice, and Plan trigger
  const composer = (
    <div className="w-full rounded-xl border border-[#373A40] bg-[#17181B] transition-colors duration-150 focus-within:border-[#7C818B]">
      {attachmentNote && (
        <div className="mx-3 mt-3 flex items-center justify-between rounded-md border border-[#27292E] bg-[#111214] px-2.5 py-1 text-xs text-[#70C69B]">
          <span>{attachmentNote}</span>
          <button type="button" onClick={() => setAttachmentNote(null)} className="text-[#7C818B] hover:text-[#F0F1F3]">
            <X className="h-3 w-3" />
          </button>
        </div>
      )}
      {error && <p role="alert" className="px-4 pt-2.5 text-xs text-[#E27D83]">{error}</p>}
      {pendingApproval !== null && <p role="status" className="px-4 pt-2.5 text-xs text-[#E1B36A]">This action is awaiting approval. <Link to="/app/trust" className="underline">Review in Trust & Approvals</Link></p>}
      <textarea
        id="vas-goal-composer"
        name="goal"
        aria-label="Universal VAS Command Composer"
        rows={isIdle ? 2 : 1}
        value={input}
        onChange={(e) => setInput(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.shiftKey) {
            e.preventDefault();
            void handleSend();
          }
        }}
        placeholder="Give VAS a goal, question or task"
        className="w-full resize-none bg-transparent px-4 pt-3.5 pb-1 text-[15px] leading-relaxed text-[#F0F1F3] placeholder-[#7C818B] focus:outline-none"
      />

      <div className="flex items-center justify-between gap-2 px-2 pb-2 pt-1">
        <div className="flex items-center gap-0.5">
          <label
            title="Attach PDF, image, or document"
            className="flex h-8 w-8 cursor-pointer items-center justify-center rounded-md text-[#A0A4AD] transition-colors hover:bg-[#202126] hover:text-[#F0F1F3]"
          >
            <Paperclip className="h-4 w-4" />
            <input
              type="file"
              accept=".pdf,.png,.jpg,.jpeg,.md,.txt"
              className="hidden"
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) void handleAttachFile(f);
              }}
            />
          </label>
          <Link
            to="/app/multimodal"
            aria-label="Open voice and document input"
            title="Voice input is available in the Multimodal workspace"
            className="flex h-8 w-8 items-center justify-center rounded-md text-[#A0A4AD] hover:bg-[#202126] hover:text-[#F0F1F3]"
          ><Mic className="h-4 w-4" /></Link>
          <button
            type="button"
            onClick={() => void handleOpenPlanEditor()}
            disabled={generatingPlan || savingPlan || startingRun || runInProgress}
            title="Generate editable DAG plan"
            className="ml-0.5 inline-flex h-8 items-center gap-1.5 rounded-md px-2 text-xs text-[#A0A4AD] transition-colors hover:bg-[#202126] hover:text-[#F0F1F3]"
          >
            <Workflow className="h-3.5 w-3.5" />
            <span className="hidden sm:inline">Plan</span>
          </button>
        </div>

        <div className="flex items-center gap-2.5">
          <span className="hidden font-mono text-[11px] text-[#7C818B] sm:inline">
            Enter to send · Shift+Enter for new line
          </span>
          <button
            type="button"
            aria-label="Send message"
            disabled={sending || !input.trim()}
            onClick={() => void handleSend()}
            className="inline-flex h-8 w-8 items-center justify-center rounded-md bg-[#F0F1F3] text-[#0B0C0E] transition-opacity hover:opacity-90 disabled:opacity-30"
          >
            <ArrowUp className="h-4 w-4" />
          </button>
        </div>
      </div>
    </div>
  );

  // =========================================================================
  // A. Idle State — Dual-shell 3D particle orb + time greeting + stacked prompts
  // =========================================================================
  if (isIdle) {
    return (
      <motion.div
        initial={reducedMotion ? false : { opacity: 0, y: 6 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.35 }}
        className="mx-auto flex min-h-full max-w-2xl flex-col items-center justify-center gap-7 py-6 sm:py-10"
      >
        <div className="flex flex-col items-center">
          <VasIntelligenceCore
            state={coreState}
            size={264}
            audioLevel={audioLevel}
            activeSpecialistCount={activeSpecialists.length}
            reducedMotion={reducedMotion}
            webglEnabled={webglEnabled}
            showLabel={true}
          />
        </div>

        <div className="flex flex-col items-center gap-1.5 text-center">
          <h2 className="text-2xl font-medium tracking-tight text-[#F0F1F3]">
            {getTimeGreeting()}
          </h2>
          <p className="text-sm text-[#A0A4AD]">What should VAS work on?</p>
        </div>

        {composer}

        <ul
          aria-label="Suggestions"
          className="flex w-full flex-col divide-y divide-[#27292E] overflow-hidden rounded-lg border border-[#27292E]"
        >
          {SUGGESTED_PROMPTS.map((item) => (
            <li key={item.label}>
              <button
                type="button"
                onClick={() => void handleSend(item.prompt)}
                className="flex w-full items-center justify-between gap-4 bg-[#111214] px-4 py-2.5 text-left text-sm text-[#A0A4AD] transition-colors hover:bg-[#17181B] hover:text-[#F0F1F3]"
              >
                <span>{item.label}</span>
                <span className="font-mono text-xs text-[#7C818B]" aria-hidden="true">
                  ↵
                </span>
              </button>
            </li>
          ))}
        </ul>
      </motion.div>
    );
  }

  // =========================================================================
  // B. Active Conversation + Optional Split-View Artifact / DAG Workspace
  // =========================================================================
  return (
    <div className={`mx-auto grid h-full max-w-6xl gap-6 ${artifactPane !== "none" ? "lg:grid-cols-[1fr_420px]" : "max-w-3xl"}`}>
      {/* Left: Editorial Conversation Stream */}
      <div className="flex min-h-0 flex-col">
        <div className="mb-4 flex items-center justify-between border-b border-[#27292E] pb-2.5 text-xs">
          <div className="flex items-center gap-2.5">
            <VasIntelligenceCore
              state={coreState}
              size={28}
              audioLevel={audioLevel}
              activeSpecialistCount={activeSpecialists.length}
              reducedMotion={reducedMotion}
              webglEnabled={webglEnabled}
              showLabel={false}
            />
            <StatusPill value={coreState} />
          </div>
          <div className="flex items-center gap-2">
            {turns.length > 0 && (
              <button
                type="button"
                onClick={handleExport}
                className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-[#A0A4AD] hover:bg-[#17181B] hover:text-[#F0F1F3]"
              >
                <Download className="h-3.5 w-3.5" /> Export
              </button>
            )}
            <button
              type="button"
              onClick={() => setArtifactPane((p) => (p === "dag" ? "none" : "dag"))}
              className="inline-flex items-center gap-1 rounded-md border border-[#27292E] px-2 py-1 text-[#A0A4AD] hover:bg-[#17181B] hover:text-[#F0F1F3]"
            >
              <Workflow className="h-3.5 w-3.5" /> {artifactPane === "dag" ? "Hide Plan" : "Plan"}
            </button>
          </div>
        </div>

        {/* Readable Message Rhythm (no giant card boxes around every reply) */}
        <div className="flex-1 space-y-6 overflow-y-auto pb-6 pr-1">
          {turns.map((turn) => {
            const isUser = turn.role === "user";
            const showDetails = Boolean(expandedEvidence[turn.id]);
            return (
              <div key={turn.id} className={isUser ? "flex justify-end" : "space-y-2"}>
                {isUser ? (
                  <div className="max-w-xl rounded-xl bg-[#17181B] px-4 py-2.5 text-sm leading-relaxed text-[#F0F1F3]">
                    {turn.content}
                  </div>
                ) : (
                  <div className="space-y-2">
                    <div className="flex items-center justify-between text-xs">
                      <div className="flex items-center gap-2.5">
                        <span className="font-medium text-[#F0F1F3]">VAS</span>
                        <StatusPill value={turn.verification_status || "unverified"} />
                        {turn.is_fixture && <StatusPill value="fixture" />}
                        {turn.degraded && <StatusPill value="degraded" />}
                      </div>
                      <button
                        type="button"
                        aria-label="Copy response"
                        onClick={() => void navigator.clipboard?.writeText(turn.content)}
                        className="rounded p-1 text-[#696E78] hover:bg-[#17181B] hover:text-[#F0F1F3]"
                      >
                        <Copy className="h-3.5 w-3.5" />
                      </button>
                    </div>

                    {(turn.provider || turn.model) && <p className="text-[11px] text-[#A0A4AD]">Provider: {turn.provider || "not reported"} · Model: {turn.model || "not reported"}</p>}
                    <p className="whitespace-pre-wrap text-[14px] leading-7 text-[#F0F1F3]">
                      {renderInlineMarkdown(turn.content)}
                    </p>

                    {((turn.tool_traces && turn.tool_traces.length > 0) ||
                      (turn.specialists && turn.specialists.length > 0)) && (
                      <div className="pt-1">
                        <button
                          type="button"
                          onClick={() =>
                            setExpandedEvidence((prev) => ({ ...prev, [turn.id]: !prev[turn.id] }))
                          }
                          className="inline-flex items-center gap-1 text-xs text-[#696E78] hover:text-[#A0A4AD]"
                        >
                          {showDetails ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
                          Execution trace ({turn.tool_traces?.length || 0}{" "}
                          {(turn.tool_traces?.length || 0) === 1 ? "tool" : "tools"},{" "}
                          {turn.specialists?.length || 0}{" "}
                          {(turn.specialists?.length || 0) === 1 ? "specialist" : "specialists"})
                        </button>
                        {showDetails && (
                          <div className="mt-2 space-y-2 border-l border-[#27292E] pl-3 font-mono text-[11px] text-[#A0A4AD]">
                            <div className="flex flex-wrap gap-x-4 gap-y-1 text-[#696E78]">
                              {turn.mode && <span>Mode: <span className="text-[#F0F1F3]">{turn.mode}</span></span>}
                              {turn.specialists && (
                                <span>Agents: <span className="text-[#F0F1F3]">{turn.specialists.join(", ")}</span></span>
                              )}
                              {turn.verification_status && (
                                <span>Verification: <span className="text-[#F0F1F3]">{turn.verification_status}</span></span>
                              )}
                            </div>
                            {turn.tool_traces?.map((t, i) => {
                              const argsObj = t.redacted_args || t.args;
                              return (
                                <div key={i} className="space-y-1 rounded border border-[#27292E] bg-[#0B0C0E] p-2">
                                  <div className="flex items-center justify-between gap-2">
                                    <span className="text-[#81B4E8]">{t.tool_name}</span>
                                    <span className="text-[#A0A4AD]">
                                      {t.outcome}
                                      {t.duration_ms !== undefined ? ` · ${t.duration_ms}ms` : ""}
                                    </span>
                                  </div>
                                  {argsObj && Object.keys(argsObj).length > 0 && (
                                    <div className="truncate text-[10px] text-[#696E78]">
                                      args: {JSON.stringify(argsObj)}
                                    </div>
                                  )}
                                  {t.output && Object.keys(t.output).length > 0 && (
                                    <pre className="max-h-24 overflow-auto whitespace-pre-wrap text-[10px] text-[#A0A4AD]">
                                      {JSON.stringify(t.output, null, 2)}
                                    </pre>
                                  )}
                                  {t.approval_id && (
                                    <div className="text-[10px] text-[#E1B36A]">
                                      Approval required: {t.approval_id}
                                    </div>
                                  )}
                                  {t.error && (
                                    <div className="text-[10px] text-[#E27D83]">Error: {t.error}</div>
                                  )}
                                </div>
                              );
                            })}
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </div>

        <div className="pt-2">{composer}</div>
      </div>

      {/* Right: Contextual Artifact or Editable DAG Split-View */}
      {artifactPane !== "none" && (
        <div className="flex min-h-0 flex-col rounded-xl border border-[#27292E] bg-[#111214] p-4">
          <div className="mb-3 flex items-center justify-between border-b border-[#27292E] pb-2.5">
            <span className="text-xs font-medium text-[#F0F1F3]">
              {artifactPane === "dag" ? `Execution Plan (v${planVersion})` : activeArtifact?.title || "Artifact"}
            </span>
            <button
              type="button"
              aria-label="Close artifact pane"
              onClick={() => setArtifactPane("none")}
              className="rounded p-1 text-[#696E78] hover:text-[#F0F1F3]"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>

          {artifactPane === "artifact" && activeArtifact ? (
            <pre className="flex-1 overflow-auto rounded-lg bg-[#0B0C0E] p-3 font-mono text-[11px] leading-relaxed text-[#A0A4AD]">
              {JSON.stringify(activeArtifact.data, null, 2)}
            </pre>
          ) : (
            <div className="flex-1 space-y-3 overflow-y-auto text-xs">
              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={handleStartDag}
                  disabled={!goalId || startingRun || runInProgress || generatingPlan || savingPlan || planDirty}
                  className="inline-flex items-center gap-1 rounded-md bg-[#F0F1F3] px-3 py-1.5 font-medium text-[#0B0C0E] disabled:opacity-40"
                >
                  <Play className="h-3 w-3" /> {startingRun ? "Starting…" : "Execute plan"}
                </button>
                <button
                  type="button"
                  onClick={() => {
                    if (planSteps.some((s) => s.step_key === "step_create_task")) return;
                    setPlanDirty(true);
                    setPlanSteps([
                      ...planSteps,
                      {
                        step_key: "step_create_task",
                        title: "Create checklist task (Approval required)",
                        description: "Medium-risk write requiring human approval.",
                        expected_output: "Persisted task",
                        depends_on: planSteps.length ? [planSteps[planSteps.length - 1].step_key] : [],
                        agent_role: "specialist",
                        tool_hint: "task_mutate",
                        tool_args: { action: "create", title: input.trim().slice(0, 240) || "Review the checklist", priority: 1, estimated_minutes: 30 },
                        risk_preview: "medium",
                      },
                    ]);
                  }}
                  disabled={!goalId || startingRun || runInProgress || generatingPlan || savingPlan}
                  className="rounded-md border border-[#27292E] px-2.5 py-1.5 text-[#A0A4AD] hover:text-[#F0F1F3] disabled:opacity-40"
                >
                  + Approval step
                </button>
                {goalId && planSteps.length > 0 && !runInProgress && (
                  <button
                    type="button"
                    onClick={() => void savePlan()}
                    disabled={savingPlan || startingRun || generatingPlan}
                    className="rounded-md border border-[#27292E] px-2.5 py-1.5 text-[#A0A4AD] hover:text-[#F0F1F3]"
                  >
                    {savingPlan ? "Saving…" : `Save v${planVersion + 1}`}
                  </button>
                )}
              </div>

              {planDirty && <p role="status" className="text-xs text-[#E1B36A]">Save your plan changes before executing.</p>}
              {generatingPlan && <p role="status" className="text-xs text-[#A0A4AD]">Generating the plan…</p>}

              {planProvenance && <div className="space-y-1 text-[11px] text-[#A0A4AD]">
                <p>Plan source: {String(planProvenance.provider || "not reported")} · Model: {String(planProvenance.model || "not reported")}</p>
                <div className="flex flex-wrap gap-2"><StatusPill value="unverified" />{planProvenance.is_fixture === true && <StatusPill value="fixture" />}{planProvenance.degraded === true && <StatusPill value="degraded" />}</div>
                <p>Review the plan before execution; tool results are checked during the run.</p>
              </div>}

              {/* Understated Execution Timeline */}
              <div className="divide-y divide-[#27292E] rounded-lg border border-[#27292E] bg-[#0B0C0E]">
                {planSteps.map((st, idx) => (
                  <div key={String(st.step_key)} className="p-2.5">
                    <div className="flex items-center justify-between gap-2">
                      <input
                        aria-label={`Step ${idx + 1} title`}
                        disabled={runInProgress || startingRun || generatingPlan || savingPlan}
                        value={String(st.title)}
                        onChange={(e) => {
                          const next = [...planSteps];
                          next[idx] = { ...next[idx], title: e.target.value };
                          setPlanSteps(next);
                          setPlanDirty(true);
                        }}
                        className="flex-1 bg-transparent font-medium text-[#F0F1F3] focus:outline-none"
                      />
                      <StatusPill value={String(st.risk_preview || "low")} />
                    </div>
                    {st.tool_hint === "task_mutate" && (st.tool_args as { action?: string } | undefined)?.action === "create" && (
                      <label className="mt-2 block text-xs text-[#A0A4AD]">
                        Task to save after approval
                        <input
                          value={String((st.tool_args as { title?: string }).title || "")}
                          maxLength={240}
                          disabled={runInProgress || startingRun || generatingPlan || savingPlan}
                          onChange={(event) => {
                            const title = event.target.value;
                            setPlanSteps((steps) => steps.map((step, index) => index === idx
                              ? { ...step, tool_args: { ...(step.tool_args as object), title } }
                              : step));
                            setPlanDirty(true);
                          }}
                          className="mt-1 block w-full rounded border border-[#27292E] bg-[#111214] p-2 text-[#F0F1F3]"
                        />
                      </label>
                    )}
                    <div className="mt-1 font-mono text-[10px] text-[#696E78]">
                      {String(st.agent_role)} · {String(st.tool_hint || "synthesis")}
                    </div>
                  </div>
                ))}
              </div>

              {activeRun && (
                <div className="space-y-2.5 border-t border-[#27292E] pt-3">
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-2">
                      <StatusPill value={String(activeRun.status)} />
                      {Boolean(activeRun.outcome) && <StatusPill value={String(activeRun.outcome)} />}
                    </div>
                    <div className="flex gap-1.5">
                      <button
                        type="button"
                        onClick={() => void stopRun()}
                        disabled={stoppingRun || !runInProgress || activeRun.cancel_requested === true}
                        className="inline-flex items-center gap-1 rounded border border-[#27292E] px-2 py-1 text-[11px] text-[#E27D83]"
                      >
                        <Square className="h-2.5 w-2.5" /> {stoppingRun ? "Stopping…" : "Stop"}
                      </button>
                      <button
                        type="button"
                        onClick={() => void startRun(String(activeRun.goal_id), Number(activeRun.plan_version))}
                        disabled={startingRun || runInProgress || savingPlan || generatingPlan || planDirty}
                        className="inline-flex items-center gap-1 rounded border border-[#27292E] px-2 py-1 text-[11px] text-[#A0A4AD]"
                      >
                        <RotateCcw className="h-2.5 w-2.5" /> Rerun
                      </button>
                    </div>
                  </div>
                  <p className="text-[11px] text-[#A0A4AD]">Run source: {String(activeRun.provider || "not reported")} · Model: {String(activeRun.model || "not reported")} · Retries: {String(activeRun.retry_count ?? 0)}</p>
                  <div className="flex flex-wrap gap-2">{activeRun.is_fixture === true && <StatusPill value="fixture" />}{activeRun.degraded === true && <StatusPill value="degraded" />}</div>
                  {activeRun.status === "awaiting_approval" && <Link to="/app/trust" className="text-xs text-[#E1B36A] underline">Review the pending action in Trust & Approvals</Link>}
                  {activeRun.status === "pending" && <p className="text-xs text-[#A0A4AD]">Waiting for the background worker. You can stop this run while it is queued.</p>}
                  {Boolean(activeRun.final_summary) && (
                    <p className="text-[11px] text-[#A0A4AD]">{String(activeRun.final_summary)}</p>
                  )}
                  <div className="space-y-1.5">
                    {((activeRun.steps as Array<Record<string, unknown>>) || []).map((rs) => (
                      <div key={String(rs.id)} className="rounded border border-[#27292E] bg-[#0B0C0E] p-2 font-mono text-[10px]">
                        <div className="flex items-center justify-between gap-2">
                          <span className="truncate text-[#F0F1F3]">{String(rs.step_key)} · {String(rs.agent_role)}</span>
                          <span className="text-[#A0A4AD]">{String(rs.status)} (try {String(rs.attempts ?? 1)})</span>
                        </div>
                        {Boolean(rs.approval_id) && (
                          <div className="mt-1 text-[#E1B36A]">Paused for approval ({String(rs.approval_id).slice(0, 8)}…)</div>
                        )}
                        {Boolean(rs.output) && Object.keys(rs.output as object).length > 0 && (
                          <pre className="mt-1 max-h-20 overflow-auto whitespace-pre-wrap text-[#696E78]">
                            {JSON.stringify(rs.output, null, 2)}
                          </pre>
                        )}
                      </div>
                    ))}
                  </div>
                  {sseEvents.length > 0 && (
                    <div className="max-h-36 space-y-1 overflow-y-auto rounded bg-[#0B0C0E] p-2 font-mono text-[10px] text-[#696E78]">
                      {sseEvents.map((ev) => (
                        <div key={String(ev.seq)}>
                          #{String(ev.seq)} {String(ev.event_type)}
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
};

export default CommandCenterPage;
