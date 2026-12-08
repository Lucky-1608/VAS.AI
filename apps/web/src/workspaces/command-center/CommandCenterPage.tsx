import React, { useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { motion } from "motion/react";
import {
  ArrowUp,
  ChevronDown,
  ChevronRight,
  Copy,
  Download,
  Mic,
  MicOff,
  Paperclip,
  Play,
  RotateCcw,
  Square,
  Workflow,
  X,
} from "lucide-react";
import { api } from "../../lib/api";
import { useVasStore } from "../../stores/useVasStore";
import { useAudioAnalyzer } from "../../hooks/useAudioAnalyzer";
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
    conversationId,
    turns,
    setConversation,
    appendTurn,
    audioLevel,
    setAudioLevel,
    reducedMotion,
    webglEnabled,
  } = useVasStore();

  const audio = useAudioAnalyzer();
  useEffect(() => {
    setAudioLevel(audio.amplitude);
    if (audio.isRecording) setCoreState("listening");
  }, [audio.amplitude, audio.isRecording, setAudioLevel, setCoreState]);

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
  const [activeRun, setActiveRun] = useState<Record<string, unknown> | null>(null);
  const [sseEvents, setSseEvents] = useState<Array<Record<string, unknown>>>([]);
  const [injectFailure, setInjectFailure] = useState(false);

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

      setConversation(String(res.conversation_id));
      const specialists = (res.selected_specialists as string[]) || [];
      const traces = (res.tool_traces as Array<{ tool_name: string; outcome: string; duration_ms?: number }>) || [];
      const verification = String(res.verification_status || "verified");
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

      setCoreState(verification === "verified" ? "completed" : "awaiting_approval");
      refreshShared();
    } catch (e) {
      setError(e instanceof Error ? e.message : "VAS request failed");
      setCoreState("error");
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
    const promptText =
      input.trim() ||
      "Read uploaded hackathon requirements, inspect open tasks, calculate total budget (120 + 35 + 45), and verify completeness.";
    setArtifactPane("dag");
    setError(null);
    setCoreState("planning");
    try {
      const res = await api.post<{
        goal: { id: string };
        plan: { version: number; steps: Array<Record<string, unknown>> };
      }>("/api/v1/goals", {
        title: promptText.slice(0, 80),
        prompt: promptText,
        domain: "autonomous",
      });
      setGoalId(res.goal.id);
      setPlanVersion(res.plan.version);
      setPlanSteps(res.plan.steps);
      setActiveRun(null);
      setSseEvents([]);
      setCoreState("idle");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Unable to generate plan");
      setCoreState("error");
    }
  };

  const handleStartDag = async () => {
    if (!goalId) return;
    setCoreState("executing_tools");
    setError(null);
    try {
      const run = await api.post<Record<string, unknown>>(`/api/v1/goals/${goalId}/start`, {
        plan_version: planVersion,
        execute_inline: true,
        inject_failure_step_key: injectFailure ? "step_calc" : null,
      });
      setActiveRun(run);
      setSseEvents(await api.fetchSseEvents(String(run.id), 0));
      refreshShared();
      setCoreState(
        run.status === "awaiting_approval" ? "awaiting_approval" : run.status === "done" ? "completed" : "error"
      );
    } catch (e) {
      setError(e instanceof Error ? e.message : "Plan execution failed");
      setCoreState("error");
    }
  };

  const handleExport = () => {
    const md = turns
      .map((t) => `## ${t.role === "user" ? "User" : "VAS"}\n\n${t.content}\n`)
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
      {error && <p className="px-4 pt-2.5 text-xs text-[#E27D83]">{error}</p>}
      {audio.error && <p className="px-4 pt-2.5 text-xs text-[#E1B36A]">{audio.error}</p>}

      {audio.isRecording && (
        <div className="mx-3 mt-3 flex h-6 items-center gap-1 rounded-md bg-[#0B0C0E] px-2.5" aria-label="Live microphone waveform">
          <span className="mr-1.5 font-mono text-[10px] text-[#81B4E8]">Listening</span>
          {audio.waveform.map((v, i) => (
            <div
              key={i}
              className="w-0.5 rounded-full bg-[#81B4E8] transition-all duration-75"
              style={{ height: `${Math.max(3, Math.round(v * 18))}px` }}
            />
          ))}
        </div>
      )}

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
        placeholder={audio.isRecording ? "Listening…" : "Give VAS a goal, question or task"}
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
          <button
            type="button"
            aria-label={audio.isRecording ? "Stop microphone" : "Push to talk"}
            onClick={() => (audio.isRecording ? audio.stop() : void audio.start())}
            className={`flex h-8 w-8 items-center justify-center rounded-md transition-colors ${
              audio.isRecording ? "bg-[#202126] text-[#F0F1F3]" : "text-[#A0A4AD] hover:bg-[#202126] hover:text-[#F0F1F3]"
            }`}
          >
            {audio.isRecording ? <MicOff className="h-4 w-4" /> : <Mic className="h-4 w-4" />}
          </button>
          <button
            type="button"
            onClick={() => void handleOpenPlanEditor()}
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
                        {turn.verification_status && <StatusPill value={turn.verification_status} />}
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
                  disabled={!goalId}
                  className="inline-flex items-center gap-1 rounded-md bg-[#F0F1F3] px-3 py-1.5 font-medium text-[#0B0C0E] disabled:opacity-40"
                >
                  <Play className="h-3 w-3" /> Execute plan
                </button>
                <button
                  type="button"
                  onClick={() => {
                    if (planSteps.some((s) => s.step_key === "step_create_task")) return;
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
                        tool_args: { action: "create", title: "Verify VAS submission", priority: 1, estimated_minutes: 30 },
                        risk_preview: "medium",
                      },
                    ]);
                  }}
                  className="rounded-md border border-[#27292E] px-2.5 py-1.5 text-[#A0A4AD] hover:text-[#F0F1F3]"
                >
                  + Approval step
                </button>
                {goalId && (
                  <button
                    type="button"
                    onClick={async () => {
                      const res = await api.put<{ version: number; steps: Array<Record<string, unknown>> }>(
                        `/api/v1/goals/${goalId}/plan`,
                        { summary: `Edited v${planVersion + 1}`, steps: planSteps }
                      );
                      setPlanVersion(res.version);
                      setPlanSteps(res.steps);
                    }}
                    className="rounded-md border border-[#27292E] px-2.5 py-1.5 text-[#A0A4AD] hover:text-[#F0F1F3]"
                  >
                    Save v{planVersion + 1}
                  </button>
                )}
              </div>

              <label className="flex items-center gap-2 text-[11px] text-[#696E78]">
                <input type="checkbox" checked={injectFailure} onChange={(e) => setInjectFailure(e.target.checked)} />
                Test recovery with controlled transient step failure
              </label>

              {/* Understated Execution Timeline */}
              <div className="divide-y divide-[#27292E] rounded-lg border border-[#27292E] bg-[#0B0C0E]">
                {planSteps.map((st, idx) => (
                  <div key={String(st.step_key)} className="p-2.5">
                    <div className="flex items-center justify-between gap-2">
                      <input
                        value={String(st.title)}
                        onChange={(e) => {
                          const next = [...planSteps];
                          next[idx] = { ...next[idx], title: e.target.value };
                          setPlanSteps(next);
                        }}
                        className="flex-1 bg-transparent font-medium text-[#F0F1F3] focus:outline-none"
                      />
                      <StatusPill value={String(st.risk_preview || "low")} />
                    </div>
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
                        onClick={async () => {
                          await api.post(`/api/v1/runs/${activeRun.id}/cancel`);
                          setActiveRun(await api.get(`/api/v1/runs/${activeRun.id}`));
                        }}
                        className="inline-flex items-center gap-1 rounded border border-[#27292E] px-2 py-1 text-[11px] text-[#E27D83]"
                      >
                        <Square className="h-2.5 w-2.5" /> Stop
                      </button>
                      <button
                        type="button"
                        onClick={async () => {
                          const fresh = await api.post<Record<string, unknown>>(`/api/v1/runs/${activeRun.id}/rerun`);
                          setActiveRun(fresh);
                          setSseEvents(await api.fetchSseEvents(String(fresh.id), 0));
                        }}
                        className="inline-flex items-center gap-1 rounded border border-[#27292E] px-2 py-1 text-[11px] text-[#A0A4AD]"
                      >
                        <RotateCcw className="h-2.5 w-2.5" /> Rerun
                      </button>
                    </div>
                  </div>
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
