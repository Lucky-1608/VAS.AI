import React, { useEffect, useRef, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Activity, Mic, Play, Trash2, Upload } from "lucide-react";
import { api, UserSession } from "../lib/api";
import { Panel, StatusBadge } from "../components/ErrorBoundary";
import { coreStateForOutcome } from "../lib/outcomes";
import { CoreState } from "../components/VasOrb";

interface SharedProps {
  user: UserSession;
  onCoreState: (s: CoreState) => void;
  onRefreshApprovals: () => void;
}

// =========================================================================
// Analytics Studio (Notebook Layout: Read-Only DuckDB + SQLGlot + Recharts)
// =========================================================================
export const AnalyticsStudioWorkspace: React.FC<SharedProps> = ({ onCoreState }) => {
  const [datasets, setDatasets] = useState<Array<Record<string, unknown>>>([]);
  const [selectedId, setSelectedId] = useState<string>("");
  const [question, setQuestion] = useState("Show total revenue_usd by region");
  const [result, setResult] = useState<Record<string, unknown> | null>(null);
  const [anomalies, setAnomalies] = useState<Record<string, unknown> | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const load = async () => {
    const list = await api.get<Array<Record<string, unknown>>>("/api/v1/analytics/datasets");
    setDatasets(list);
    if (list.length > 0 && !selectedId) setSelectedId(String(list[0].id));
  };

  useEffect(() => {
    void load().catch((err) => setError(err instanceof Error ? err.message : "Unable to load datasets."));
  }, []);

  const runQuery = async () => {
    if (!selectedId || loading) return;
    setError(null);
    setLoading(true);
    onCoreState("executing_tools");
    try {
      const res = await api.post<Record<string, unknown>>("/api/v1/analytics/query", {
        dataset_id: selectedId,
        question,
      });
      setResult(res);
      onCoreState(coreStateForOutcome(res.status));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Query blocked");
      onCoreState("error");
    } finally {
      setLoading(false);
    }
  };

  const uploadCsv = async (file: File) => {
    setError(null);
    try {
      const fd = new FormData();
      fd.append("name", file.name);
      fd.append("file", file);
      const created = await api.post<Record<string, unknown>>("/api/v1/analytics/datasets/upload", fd);
      await load();
      setSelectedId(String(created.id));
    } catch (err) { setError(err instanceof Error ? err.message : "CSV upload failed."); onCoreState("failed"); }
  };

  const chartSpec = (result?.chart_spec as { type?: string; x_key?: string; y_keys?: string[] }) || {};
  const rows = (result?.rows as Array<Record<string, unknown>>) || [];

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-[#27292E] pb-4">
        <div>
          <h1 className="text-lg font-medium tracking-tight text-[#F0F1F3]">Analytics</h1>
          <p className="mt-1 text-xs text-[#696E78]">
            Read-only SQL analysis over scoped CSV datasets with AST validation and anomaly detection.
          </p>
        </div>
        <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-md border border-[#373A40] bg-[#17181B] px-3 py-1.5 text-xs text-[#F0F1F3] transition-colors hover:bg-[#202126]">
          <Upload className="h-3.5 w-3.5" />
          Upload CSV
          <input
            type="file"
            accept=".csv,text/csv"
            className="hidden"
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (f) void uploadCsv(f);
            }}
          />
        </label>
      </div>

      {/* Notebook Query Bar */}
      <Panel title="Query Dataset">
        <div className="grid gap-2.5 sm:grid-cols-[240px_1fr_auto]">
          <select
            value={selectedId}
            onChange={(e) => setSelectedId(e.target.value)}
            className="rounded-md border border-[#27292E] bg-[#0B0C0E] px-2.5 py-2 text-xs text-[#F0F1F3]"
          >
            {datasets.map((d) => (
              <option key={String(d.id)} value={String(d.id)}>
                {String(d.name)} ({String(d.row_count)} rows)
              </option>
            ))}
          </select>
          <input
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") void runQuery();
            }}
            className="rounded-md border border-[#27292E] bg-[#0B0C0E] px-3 py-2 text-xs text-[#F0F1F3]"
            placeholder="Ask a metric question (e.g., Show total revenue_usd by region)"
          />
          <button
            type="button"
            disabled={loading}
            onClick={() => void runQuery()}
            className="inline-flex items-center justify-center gap-1.5 rounded-md bg-[#F0F1F3] px-4 py-2 text-xs font-medium text-[#0B0C0E] transition-opacity hover:opacity-90 disabled:opacity-40"
          >
            <Play className="h-3.5 w-3.5" />
            Run query
          </button>
        </div>

        <div className="mt-3 flex items-center gap-2">
          <button
            type="button"
            onClick={async () => {
              if (!selectedId) return;
              try { setAnomalies(await api.get<Record<string, unknown>>(`/api/v1/analytics/datasets/${selectedId}/anomalies`)); }
              catch (err) { setError(err instanceof Error ? err.message : "Anomaly scan failed."); }
            }}
            className="inline-flex items-center gap-1.5 rounded-md border border-[#27292E] bg-[#0B0C0E] px-3 py-1.5 text-xs text-[#A0A4AD] transition-colors hover:border-[#373A40] hover:text-[#F0F1F3]"
          >
            <Activity className="h-3.5 w-3.5" />
            Scan anomalies & missing values
          </button>
        </div>

        {anomalies && (
          <div className="mt-3 rounded-md border border-[#E1B36A]/25 bg-[#0B0C0E] p-3 text-xs">
            <div className="font-medium text-[#E1B36A]">
              {((anomalies.anomalies as unknown[]) || []).length} outlier(s) ·{" "}
              {((anomalies.missing_value_warnings as unknown[]) || []).length} missing-value warning(s)
            </div>
            <pre className="mt-2 max-h-36 overflow-auto font-mono text-[11px] text-[#A0A4AD]">
              {JSON.stringify(anomalies, null, 2)}
            </pre>
          </div>
        )}
        {error && <p className="mt-2 text-xs text-[#E27D83]">{error}</p>}
      </Panel>

      {result && (
        <Panel
          title="Query Output"
          subtitle={String(result.explanation || result.clarification_prompt || "")}
          action={<StatusBadge value={String(result.status)} />}
        >
          {Boolean(result.generated_sql) && (
            <pre className="mb-4 overflow-auto rounded-md border border-[#27292E] bg-[#0B0C0E] p-3 font-mono text-xs text-[#A0A4AD]">
              {String(result.generated_sql)}
            </pre>
          )}

          {rows.length > 0 && chartSpec.x_key && chartSpec.y_keys && chartSpec.y_keys.length > 0 && (
            <div className="mb-4 h-64 w-full rounded-md border border-[#27292E] bg-[#0B0C0E] p-3">
              <ResponsiveContainer width="100%" height="100%">
                {chartSpec.type === "line" ? (
                  <LineChart data={rows}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#27292E" />
                    <XAxis dataKey={chartSpec.x_key} stroke="#696E78" fontSize={11} />
                    <YAxis stroke="#696E78" fontSize={11} />
                    <Tooltip contentStyle={{ backgroundColor: "#111214", borderColor: "#373A40", fontSize: 12 }} />
                    <Line type="monotone" dataKey={chartSpec.y_keys[0]} stroke="#9B8AFB" strokeWidth={2} />
                  </LineChart>
                ) : (
                  <BarChart data={rows}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#27292E" />
                    <XAxis dataKey={chartSpec.x_key} stroke="#696E78" fontSize={11} />
                    <YAxis stroke="#696E78" fontSize={11} />
                    <Tooltip contentStyle={{ backgroundColor: "#111214", borderColor: "#373A40", fontSize: 12 }} />
                    <Bar dataKey={chartSpec.y_keys[0]} fill="#9B8AFB" radius={[3, 3, 0, 0]} />
                  </BarChart>
                )}
              </ResponsiveContainer>
            </div>
          )}

          {rows.length > 0 && (
            <div className="overflow-auto rounded-md border border-[#27292E]">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-[#27292E] bg-[#17181B] text-[#A0A4AD]">
                  <tr>
                    {((result.columns as string[]) || []).map((col) => (
                      <th key={col} className="px-3 py-2 font-mono font-medium">
                        {col}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#27292E] bg-[#0B0C0E]">
                  {rows.map((row, i) => (
                    <tr key={i}>
                      {((result.columns as string[]) || []).map((col) => (
                        <td key={col} className="px-3 py-1.5 font-mono text-[#F0F1F3]">
                          {String(row[col] ?? "null")}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Panel>
      )}
    </div>
  );
};

// =========================================================================
// Multimodal Center (Document / PDF / Image + Push-to-Talk + Editable Intent)
// =========================================================================
export const MultimodalWorkspace: React.FC<SharedProps> = ({ onCoreState }) => {
  const [transcript, setTranscript] = useState("");
  const [listening, setListening] = useState(false);
  const [artifact, setArtifact] = useState<Record<string, unknown> | null>(null);
  const [editTitle, setEditTitle] = useState("");
  const [editDeadline, setEditDeadline] = useState("");
  const [editBudget, setEditBudget] = useState("");
  const [execResult, setExecResult] = useState<Record<string, unknown> | null>(null);
  const [error, setError] = useState<string | null>(null);

  const recognition = useRef<{ start: () => void; stop: () => void; abort: () => void; onstart: (() => void) | null; onend: (() => void) | null; onerror: (() => void) | null; onresult: ((event: any) => void) | null; lang: string } | null>(null);
  const confirmLock = useRef(false);
  const [confirming, setConfirming] = useState(false);
  useEffect(() => () => {
    const rec = recognition.current;
    if (rec) { rec.onstart = rec.onend = rec.onerror = rec.onresult = null; rec.abort(); recognition.current = null; }
  }, []);

  const toggleVoice = () => {
    if (recognition.current) { recognition.current.stop(); return; }
    setError(null);
    const SpeechRec =
      (window as unknown as { SpeechRecognition?: new () => any; webkitSpeechRecognition?: new () => any })
        .SpeechRecognition ||
      (window as unknown as { webkitSpeechRecognition?: new () => any }).webkitSpeechRecognition;
    if (!SpeechRec) {
      setError("Browser SpeechRecognition API unavailable; use the text input below.");
      return;
    }
    const rec = new SpeechRec();
    recognition.current = rec;
    rec.lang = "en-US";
    rec.onstart = () => {
      setListening(true);
      onCoreState("listening");
    };
    rec.onresult = (ev: any) => {
      const spoken = ev.results?.[0]?.[0]?.transcript || "";
      if (spoken) setTranscript(spoken);
    };
    rec.onerror = () => {
      setListening(false);
      onCoreState("idle");
      setError("Microphone capture stopped; text input remains active.");
    };
    rec.onend = () => {
      recognition.current = null;
      setListening(false);
      onCoreState("idle");
    };
    try { rec.start(); } catch { recognition.current = null; setListening(false); setError("Unable to start voice transcription. You can type the instruction instead."); }
  };

  const handleUpload = async (file: File) => {
    setError(null);
    onCoreState("executing_tools");
    try {
      const fd = new FormData();
      fd.append("file", file);
      fd.append("transcript_override", transcript);
      fd.append("cloud_consent", "false");
      const res = await api.post<Record<string, unknown>>("/api/v1/multimodal/upload", fd);
      setArtifact(res);
      const intent = (res.structured_intent as Record<string, unknown>) || {};
      setEditTitle(String(intent.goal_title || file.name));
      setEditDeadline(String(intent.deadline || ""));
      setEditBudget(((intent.budget_numbers as number[]) || []).join(", "));
      setExecResult(null);
      onCoreState("idle");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Upload failed");
      onCoreState("error");
    }
  };

  const confirmAndRun = async () => {
    if (!artifact?.id || confirmLock.current) return;
    const parts = editBudget.trim() ? editBudget.split(",").map((part) => part.trim()) : [];
    if (parts.some((part) => !part || !Number.isFinite(Number(part)))) {
      setError("Enter finite budget numbers separated by commas, or leave the budget empty.");
      return;
    }
    confirmLock.current = true;
    setConfirming(true);
    onCoreState("executing_tools");
    setError(null);
    try {
      const res = await api.post<Record<string, unknown>>(`/api/v1/multimodal/artifacts/${encodeURIComponent(String(artifact.id))}/confirm`, {
        corrected_intent: { goal_title: editTitle, deadline: editDeadline, budget_numbers: parts.map(Number) },
      });
      setExecResult(res);
      onCoreState(coreStateForOutcome(res.outcome || res.status));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to confirm the extracted input. Please retry.");
      onCoreState("failed");
    } finally { confirmLock.current = false; setConfirming(false); }
  };

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <div className="border-b border-[#27292E] pb-4">
        <h1 className="text-lg font-medium tracking-tight text-[#F0F1F3]">Multimodal</h1>
        <p className="mt-1 text-xs text-[#696E78]">
          Upload documents or images, capture voice instructions, review extracted intent, and inspect tool outcomes.
        </p>
      </div>

      <Panel title="Document & Voice Input">
        <div className="space-y-3">
          <div className="flex flex-wrap items-center gap-2.5">
            <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-md bg-[#F0F1F3] px-3.5 py-2 text-xs font-medium text-[#0B0C0E] transition-opacity hover:opacity-90">
              <Upload className="h-3.5 w-3.5" />
              Upload PDF / Image / Markdown
              <input
                type="file"
                accept=".pdf,.png,.jpg,.jpeg,.md,.txt"
                className="hidden"
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  if (f) void handleUpload(f);
                }}
              />
            </label>
            <button
              type="button"
              onClick={toggleVoice}
              className={`inline-flex items-center gap-1.5 rounded-md border px-3 py-2 text-xs transition-colors ${
                listening
                  ? "border-[#9B8AFB] bg-[#9B8AFB]/10 text-[#9B8AFB]"
                  : "border-[#27292E] bg-[#0B0C0E] text-[#A0A4AD] hover:border-[#373A40] hover:text-[#F0F1F3]"
              }`}
            >
              <Mic className="h-3.5 w-3.5" />
              {listening ? "Stop voice input" : "Start voice input"}
            </button>
          </div>
          <p className="text-[11px] text-[#A0A4AD]">Voice transcription uses your browser’s speech service. The transcript adds optional context to your next upload.</p>
          <textarea
            aria-label="Optional upload instruction"
            rows={2}
            value={transcript}
            onChange={(e) => setTranscript(e.target.value)}
            className="w-full rounded-md border border-[#27292E] bg-[#0B0C0E] p-2.5 text-xs text-[#F0F1F3]"
            placeholder="Editable transcript or instruction..."
          />
          {error && <p role="alert" className="text-xs text-[#E1B36A]">{error}</p>}
        </div>
      </Panel>

      {artifact && (
        <Panel
          title={`Extracted Intent — ${String(artifact.filename)}`}
          subtitle={`Modality: ${String(artifact.modality)} · SHA-256: ${String(artifact.content_hash).slice(0, 16)}…`}
        >
          <div className="grid gap-3 sm:grid-cols-3">
            <input
              value={editTitle}
              onChange={(e) => setEditTitle(e.target.value)}
              placeholder="Goal title"
              className="rounded-md border border-[#27292E] bg-[#0B0C0E] px-3 py-2 text-xs text-[#F0F1F3]"
            />
            <input
              value={editDeadline}
              onChange={(e) => setEditDeadline(e.target.value)}
              placeholder="Deadline (YYYY-MM-DD)"
              className="rounded-md border border-[#27292E] bg-[#0B0C0E] px-3 py-2 text-xs text-[#F0F1F3]"
            />
            <input
              value={editBudget}
              onChange={(e) => setEditBudget(e.target.value)}
              placeholder="Budget figures (comma-separated)"
              className="rounded-md border border-[#27292E] bg-[#0B0C0E] px-3 py-2 font-mono text-xs text-[#F0F1F3]"
            />
          </div>
          {Array.isArray(artifact.uncertainty_notes) && artifact.uncertainty_notes.length > 0 && (
            <ul className="mt-2.5 list-disc pl-5 text-xs text-[#E1B36A]">
              {(artifact.uncertainty_notes as string[]).map((n, i) => (
                <li key={i}>{n}</li>
              ))}
            </ul>
          )}
          <div className="mt-4 flex flex-wrap items-center justify-between gap-2">
            <button
              type="button"
              onClick={async () => {
                try { await api.delete(`/api/v1/multimodal/artifacts/${artifact.id}`); }
                catch (err) { setError(err instanceof Error ? err.message : "Unable to delete upload."); return; }
                setArtifact(null);
                setExecResult(null);
              }}
              className="inline-flex items-center gap-1.5 rounded-md border border-[#E27D83]/30 px-3 py-1.5 text-xs text-[#E27D83] hover:bg-[#E27D83]/10"
            >
              <Trash2 className="h-3.5 w-3.5" />
              Delete upload
            </button>
            <button
              type="button"
              onClick={() => void confirmAndRun()}
              disabled={confirming}
              className="rounded-md bg-[#F0F1F3] px-4 py-1.5 text-xs font-medium text-[#0B0C0E] transition-opacity hover:opacity-90"
            >
              {confirming ? "Running…" : "Confirm & run tools"}
            </button>
          </div>
        </Panel>
      )}

      {execResult && (
        <Panel title="Execution Summary">
          <p className="text-[13px] text-[#70C69B]">{String(execResult.summary)}</p>
          <pre className="mt-3 max-h-56 overflow-auto rounded-md border border-[#27292E] bg-[#0B0C0E] p-3 font-mono text-[11px] text-[#A0A4AD]">
            {JSON.stringify(execResult.tools_executed, null, 2)}
          </pre>
        </Panel>
      )}
    </div>
  );
};
