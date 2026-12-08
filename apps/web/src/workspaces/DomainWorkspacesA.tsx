import React, { useEffect, useState } from "react";
import { AlertTriangle, BookOpen, Calendar, Plus, Search, Sparkles } from "lucide-react";
import { useVasStore } from "../stores/useVasStore";
import { api } from "../lib/api";
import { Panel, StatusBadge } from "../components/ErrorBoundary";
import { CoreState } from "../components/VasOrb";

interface SharedProps {
  onCoreState: (s: CoreState) => void;
  onRefreshApprovals: () => void;
}

// =========================================================================
// Personal Workspace (Adaptive Morning Briefing, Tasks, Reminders, Memory)
// =========================================================================
export const PersonalWorkspace: React.FC<SharedProps> = () => {
  const isGuest = useVasStore((state) => state.user?.role === "guest");
  const [briefing, setBriefing] = useState<Record<string, unknown> | null>(null);
  const [memories, setMemories] = useState<Array<Record<string, unknown>>>([]);
  const [tasks, setTasks] = useState<Array<Record<string, unknown>>>([]);
  const [reminders, setReminders] = useState<Array<Record<string, unknown>>>([]);
  const [memKey, setMemKey] = useState("preferred_stack");
  const [memContent, setMemContent] = useState("Use Python 3.11 + FastAPI + PostgreSQL for backend demos.");
  const [newTaskTitle, setNewTaskTitle] = useState("");
  const [msg, setMsg] = useState<string | null>(null);

  const load = async () => {
    const [b, m, t, r] = await Promise.all([
      api.get<Record<string, unknown>>("/api/v1/personal/briefing?available_minutes=180"),
      isGuest ? [] : api.get<Array<Record<string, unknown>>>("/api/v1/personal/memories"),
      api.get<Array<Record<string, unknown>>>("/api/v1/personal/tasks"),
      api.get<Array<Record<string, unknown>>>("/api/v1/personal/reminders"),
    ]);
    setBriefing(b);
    setMemories(m);
    setTasks(t);
    setReminders(r);
  };

  useEffect(() => {
    void load().catch((err) => setMsg(err instanceof Error ? err.message : "Unable to load personal workspace."));
  }, []);

  const addMemory = async () => {
    setMsg(null);
    try {
      await api.post("/api/v1/personal/memories", {
        memory_type: "preference",
        key: memKey,
        content: memContent,
        user_confirmed: true,
        consent_granted: true,
      });
      setMsg("Saved confirmed preference.");
      await load();
    } catch (e) {
      setMsg(e instanceof Error ? e.message : "Failed to save memory");
    }
  };

  const deleteMemory = async (id: string) => {
    await api.delete(`/api/v1/personal/memories/${id}`);
    await load();
  };

  const toggleTask = async (id: string, currentStatus: string) => {
    await api.patch(`/api/v1/personal/tasks/${id}`, {
      status: currentStatus === "done" ? "todo" : "done",
    });
    await load();
  };

  const addTask = async () => {
    if (!newTaskTitle.trim()) return;
    await api.post("/api/v1/personal/tasks", { title: newTaskTitle, estimated_minutes: 45, priority: 2 });
    setNewTaskTitle("");
    await load();
  };

  const agenda = (briefing?.today_agenda as Array<Record<string, unknown>>) || [];

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <div className="border-b border-[#27292E] pb-4">
        <h1 className="text-lg font-medium tracking-tight text-[#F0F1F3]">Personal</h1>
        <p className="mt-1 text-xs text-[#696E78]">
          Adaptive daily agenda, tasks, timezone-aware reminders, and user-isolated preferences.
        </p>
      </div>

      {msg && <p role="status" className="text-xs text-[#A0A4AD]">{msg}</p>}
      {briefing && (
        <Panel
          title="Today's Adaptive Agenda"
          subtitle={String(briefing.adaptation_explanation || "")}
        >
          {agenda.length === 0 ? (
            <p className="text-xs text-[#696E78]">No scheduled agenda items for today.</p>
          ) : (
            <div className="divide-y divide-[#27292E] text-xs">
              {agenda.map((item) => (
                <div key={String(item.task_id)} className="flex flex-wrap items-center justify-between gap-2 py-2.5 first:pt-0 last:pb-0">
                  <div>
                    <div className="font-medium text-[#F0F1F3]">{String(item.title)}</div>
                    <p className="mt-0.5 text-[#696E78]">{String(item.slot_note)}</p>
                  </div>
                  <span className="font-mono text-[11px] text-[#A0A4AD]">
                    {String(item.estimated_minutes)} min · P{String(item.priority)}
                  </span>
                </div>
              ))}
            </div>
          )}
          {Array.isArray(briefing.proactive_suggestions) && briefing.proactive_suggestions.length > 0 && (
            <div className="mt-4 flex items-start gap-2 rounded-md border border-[#9B8AFB]/25 bg-[#9B8AFB]/5 px-3.5 py-2.5 text-xs text-[#A0A4AD]">
              <Sparkles className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#9B8AFB]" />
              <span>{String((briefing.proactive_suggestions[0] as Record<string, unknown>).message)}</span>
            </div>
          )}
        </Panel>
      )}

      <div className="grid gap-6 lg:grid-cols-2">
        <Panel title={`Tasks & Reminders (${tasks.length})`} subtitle="Completing tasks updates your daily plan">
          <div className="mb-3 flex gap-2">
            <input
              value={newTaskTitle}
              onChange={(e) => setNewTaskTitle(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") void addTask();
              }}
              className="flex-1 rounded-md border border-[#27292E] bg-[#0B0C0E] px-3 py-1.5 text-xs text-[#F0F1F3] placeholder:text-[#696E78]"
              placeholder="Add a personal task..."
            />
            <button
              type="button"
              onClick={() => void addTask()}
              className="inline-flex items-center gap-1 rounded-md bg-[#F0F1F3] px-3 py-1.5 text-xs font-medium text-[#0B0C0E]"
            >
              <Plus className="h-3.5 w-3.5" />
              Add
            </button>
          </div>
          <div className="divide-y divide-[#27292E] text-xs">
            {tasks.map((t) => (
              <div key={String(t.id)} className="flex items-center justify-between py-2.5">
                <label className="flex cursor-pointer items-center gap-2.5 text-[#F0F1F3]">
                  <input
                    type="checkbox"
                    checked={t.status === "done"}
                    onChange={() => void toggleTask(String(t.id), String(t.status))}
                  />
                  <span className={t.status === "done" ? "text-[#696E78] line-through" : ""}>{String(t.title)}</span>
                </label>
                <StatusBadge value={String(t.status)} />
              </div>
            ))}
          </div>
          {reminders.length > 0 && (
            <div className="mt-4 border-t border-[#27292E] pt-3">
              <div className="mb-2 flex items-center gap-1.5 text-[11px] font-medium text-[#696E78]">
                <Calendar className="h-3.5 w-3.5" />
                Scheduled reminders
              </div>
              <div className="space-y-1.5 text-xs">
                {reminders.map((r) => (
                  <div key={String(r.id)} className="flex items-center justify-between text-[#A0A4AD]">
                    <span>
                      {String(r.title)} <span className="font-mono text-[11px] text-[#696E78]">({String(r.timezone)})</span>
                    </span>
                    <StatusBadge value={String(r.status)} />
                  </div>
                ))}
              </div>
            </div>
          )}
        </Panel>

        {!isGuest && <Panel title="Quick Preferences" subtitle="User-isolated memory entries">
          <div className="space-y-3">
            <div className="grid gap-2 sm:grid-cols-[120px_1fr_auto]">
              <input
                value={memKey}
                onChange={(e) => setMemKey(e.target.value)}
                className="rounded-md border border-[#27292E] bg-[#0B0C0E] px-2.5 py-1.5 font-mono text-xs text-[#F0F1F3]"
                placeholder="Key"
              />
              <input
                value={memContent}
                onChange={(e) => setMemContent(e.target.value)}
                className="rounded-md border border-[#27292E] bg-[#0B0C0E] px-2.5 py-1.5 text-xs text-[#F0F1F3]"
                placeholder="Preference or goal"
              />
              <button
                type="button"
                onClick={() => void addMemory()}
                className="rounded-md bg-[#F0F1F3] px-3 py-1.5 text-xs font-medium text-[#0B0C0E]"
              >
                Save
              </button>
            </div>
            <div className="divide-y divide-[#27292E] text-xs">
              {memories.map((m) => (
                <div key={String(m.id)} className="flex items-start justify-between gap-2 py-2.5">
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-[#F0F1F3]">{String(m.key)}</span>
                      <StatusBadge value={String(m.memory_type)} />
                    </div>
                    <p className="mt-1 text-[#A0A4AD]">{String(m.content)}</p>
                  </div>
                  <button
                    type="button"
                    onClick={() => void deleteMemory(String(m.id))}
                    className="shrink-0 rounded border border-[#E27D83]/30 px-2 py-0.5 text-[11px] text-[#E27D83] hover:bg-[#E27D83]/10"
                  >
                    Delete
                  </button>
                </div>
              ))}
            </div>
          </div>
        </Panel>}
      </div>
    </div>
  );
};

// =========================================================================
// Research Lab (Editorial 2-Pane Report + Clickable Citation Inspector)
// =========================================================================
export const ResearchLabWorkspace: React.FC<SharedProps> = ({ onCoreState }) => {
  const [question, setQuestion] = useState(
    "Compare Llama 3.1 8B VRAM & context window limits between public docs and our local synthetic server spec."
  );
  const [session, setSession] = useState<Record<string, unknown> | null>(null);
  const [selectedFinding, setSelectedFinding] = useState<Record<string, unknown> | null>(null);
  const [followup, setFollowup] = useState("");
  const [followupAnswer, setFollowupAnswer] = useState<Record<string, unknown> | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const runResearch = async () => {
    if (loading) return;
    setError(null);
    setLoading(true);
    onCoreState("executing_tools");
    try {
      const res = await api.post<Record<string, unknown>>("/api/v1/research/sessions", {
        question,
        audience: "developer",
      });
      setSession(res);
      const findings = ((res.report as Record<string, unknown>)?.findings as Array<Record<string, unknown>>) || [];
      setSelectedFinding(findings[0] || null);
      setFollowupAnswer(null);
      onCoreState("completed");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Research failed. Please retry.");
      onCoreState("failed");
    } finally {
      setLoading(false);
    }
  };

  const askFollowup = async () => {
    if (!session?.id || !followup.trim()) return;
    setError(null);
    try {
      setFollowupAnswer(await api.post<Record<string, unknown>>(`/api/v1/research/sessions/${session.id}/followup`, { question: followup }));
    } catch (err) { setError(err instanceof Error ? err.message : "Follow-up failed. Please retry."); onCoreState("failed"); }
  };

  const report = (session?.report as Record<string, unknown>) || null;
  const findings = (report?.findings as Array<Record<string, unknown>>) || [];
  const contradictions = (session?.contradictions as Array<Record<string, unknown>>) || [];
  const subquestions = (session?.subquestions as Array<Record<string, unknown>>) || [];

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <div className="border-b border-[#27292E] pb-4">
        <h1 className="text-lg font-medium tracking-tight text-[#F0F1F3]">Research</h1>
        <p className="mt-1 text-xs text-[#696E78]">
          Synthesize uploaded documents and verified reference sources with contradiction detection and inline citations.
        </p>
      </div>

      {error && <p role="alert" className="text-xs text-[#E27D83]">{error}</p>}
      {/* Clean Search Bar */}
      <div className="flex flex-col gap-2.5 sm:flex-row">
        <div className="relative flex-1">
          <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-[#696E78]" />
          <input
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") void runResearch();
            }}
            className="w-full rounded-lg border border-[#27292E] bg-[#111214] py-2 pl-9 pr-3 text-[13px] text-[#F0F1F3] focus:border-[#373A40]"
          />
        </div>
        <button
          type="button"
          disabled={loading}
          onClick={() => void runResearch()}
          className="rounded-lg bg-[#F0F1F3] px-4 py-2 text-xs font-medium text-[#0B0C0E] transition-opacity hover:opacity-90 disabled:opacity-40"
        >
          {loading ? "Synthesizing..." : "Synthesize"}
        </button>
      </div>

      {session && report && (
        <div className="grid gap-6 lg:grid-cols-[1fr_300px]">
          {/* Editorial Report Stream */}
          <div className="space-y-5">
            <article className="rounded-lg border border-[#27292E] bg-[#111214] p-6">
              <div className="flex items-center justify-between gap-2">
                <span className="text-[11px] font-medium uppercase tracking-wider text-[#696E78]">
                  Executive Synthesis
                </span>
                <StatusBadge value={String(session.status)} />
              </div>
              <p className="mt-3 text-[14px] leading-relaxed text-[#F0F1F3]">
                {String(report.executive_summary || "")}
              </p>

              {/* Contradictions */}
              {contradictions.length > 0 && (
                <div className="mt-5 space-y-2 border-t border-[#27292E] pt-4">
                  <div className="flex items-center gap-1.5 text-xs font-medium text-[#E1B36A]">
                    <AlertTriangle className="h-3.5 w-3.5" />
                    Source discrepancies detected ({contradictions.length})
                  </div>
                  {contradictions.map((c, idx) => {
                    const rawTopic = String(c.topic || "");
                    const prettyTopic =
                      rawTopic === "vram_gb"
                        ? "VRAM (GB)"
                        : rawTopic.replace(/_/g, " ").replace(/^\w/, (ch) => ch.toUpperCase());
                    return (
                      <div key={idx} className="rounded-md border border-[#E1B36A]/25 bg-[#E1B36A]/5 p-3 text-xs">
                        <div className="font-medium text-[#F0F1F3]">{prettyTopic}</div>
                        <p className="mt-1 text-[#A0A4AD]">{String(c.explanation)}</p>
                      </div>
                    );
                  })}
                </div>
              )}

              {/* Cited Findings */}
              <div className="mt-5 space-y-2 border-t border-[#27292E] pt-4">
                <div className="text-xs font-medium text-[#A0A4AD]">Cited Findings (click to inspect source)</div>
                <div className="divide-y divide-[#27292E]">
                  {findings.map((f, idx) => {
                    const isSelected = selectedFinding === f;
                    return (
                      <button
                        key={idx}
                        type="button"
                        onClick={() => setSelectedFinding(f)}
                        className={`block w-full py-3 text-left text-xs transition-colors ${
                          isSelected ? "bg-[#17181B] px-3 -mx-3 rounded-md" : "hover:text-[#F0F1F3]"
                        }`}
                      >
                        <div className="flex items-start justify-between gap-3">
                          <span className="leading-relaxed text-[#F0F1F3]">
                            <span className="mr-1.5 font-mono text-[#9B8AFB]">[{idx + 1}]</span>
                            {String(f.claim)}
                          </span>
                          <StatusBadge value={f.supported ? "verified" : "unverified"} />
                        </div>
                        <div className="mt-1 font-mono text-[11px] text-[#696E78]">
                          {String(f.source_title)}
                        </div>
                      </button>
                    );
                  })}
                </div>
              </div>

              {/* Follow-up */}
              <div className="mt-5 border-t border-[#27292E] pt-4">
                <div className="flex gap-2">
                  <input
                    value={followup}
                    onChange={(e) => setFollowup(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") void askFollowup();
                    }}
                    placeholder="Ask a follow-up grounded in these sources..."
                    className="flex-1 rounded-md border border-[#27292E] bg-[#0B0C0E] px-3 py-1.5 text-xs text-[#F0F1F3] placeholder:text-[#696E78]"
                  />
                  <button
                    type="button"
                    onClick={() => void askFollowup()}
                    className="rounded-md border border-[#373A40] bg-[#17181B] px-3 py-1.5 text-xs text-[#F0F1F3] hover:bg-[#202126]"
                  >
                    Ask
                  </button>
                </div>
                {followupAnswer && (
                  <p className="mt-3 rounded-md border border-[#27292E] bg-[#0B0C0E] p-3 text-xs leading-relaxed text-[#A0A4AD]">
                    {String(followupAnswer.answer)}
                  </p>
                )}
              </div>
            </article>
          </div>

          {/* Right Source & Sub-question Inspector */}
          <aside className="space-y-4">
            <div className="rounded-lg border border-[#27292E] bg-[#111214] p-4">
              <div className="flex items-center gap-1.5 text-xs font-medium text-[#F0F1F3]">
                <BookOpen className="h-3.5 w-3.5 text-[#9B8AFB]" />
                Source Inspector
              </div>
              {selectedFinding ? (
                <div className="mt-3 space-y-2 text-xs">
                  <div className="font-medium text-[#F0F1F3]">{String(selectedFinding.source_title)}</div>
                  <div className="font-mono text-[11px] text-[#696E78]">
                    Type: {String(selectedFinding.source_type)}
                  </div>
                  <p className="leading-relaxed text-[#A0A4AD]">{String(selectedFinding.claim)}</p>
                  <StatusBadge value={selectedFinding.supported ? "verified" : "unverified"} />
                </div>
              ) : (
                <p className="mt-2 text-xs text-[#696E78]">Select a cited finding to inspect provenance.</p>
              )}
            </div>

            {subquestions.length > 0 && (
              <div className="rounded-lg border border-[#27292E] bg-[#111214] p-4">
                <div className="text-xs font-medium text-[#F0F1F3]">Decomposed Sub-Questions</div>
                <div className="mt-2.5 divide-y divide-[#27292E] text-xs">
                  {subquestions.map((sq) => (
                    <div key={String(sq.id)} className="py-2 first:pt-0 last:pb-0">
                      <p className="text-[#A0A4AD]">{String(sq.question)}</p>
                      <div className="mt-1">
                        <StatusBadge value={String(sq.status)} />
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </aside>
        </div>
      )}
    </div>
  );
};
