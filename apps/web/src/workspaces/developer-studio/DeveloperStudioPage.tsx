import React, { Suspense, lazy, useState } from "react";
import { Play, ShieldAlert } from "lucide-react";
import { Link } from "react-router-dom";
import { api, ApprovalRequiredError } from "../../lib/api";
import { useVasStore } from "../../stores/useVasStore";
import { StatusPill, SurfacePanel } from "../../components/ui/Primitives";

const MonacoEditor = lazy(() => import("@monaco-editor/react"));

const DEFAULT_CODE = `import sqlite3

def fetch_customer_order(db_path: str, order_id: str):
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    query = f"SELECT id, total_usd FROM orders WHERE id = '{order_id}'"
    row = cur.execute(query).fetchone()
    unit_price = row[1] / 0
    return {"id": row[0], "unit_price": unit_price}
`;

export const DeveloperStudioPage: React.FC = () => {
  const { setCoreState } = useVasStore();
  const [repoName, setRepoName] = useState("vas-os/demo-orders-service");
  const [commitSha, setCommitSha] = useState("a1b2c3d4e5");
  const [filePath, setFilePath] = useState("src/orders_service.py");
  const [codeText, setCodeText] = useState(DEFAULT_CODE);
  const [ciLog, setCiLog] = useState("FAILED tests/test_orders.py::test_unit_price - ZeroDivisionError: division by zero");
  const [review, setReview] = useState<Record<string, unknown> | null>(null);
  const [patchStatus, setPatchStatus] = useState<string | null>(null);
  const [pendingApproval, setPendingApproval] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<"findings" | "diff" | "tests">("findings");
  const [loading, setLoading] = useState(false);

  const runReview = async () => {
    if (loading) return;
    setError(null);
    setPendingApproval(false);
    setLoading(true);
    setCoreState("executing_tools");
    try {
      const res = await api.post<Record<string, unknown>>("/api/v1/developer/reviews", {
        repo_name: repoName,
        commit_sha: commitSha,
        pr_title: "PR #42: Inspect order query & division guard",
        files: { [filePath]: codeText },
        ci_log_text: ciLog,
      });
      setReview(res);
      setPatchStatus(null);
      setCoreState("completed");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Review failed. Please retry.");
      setCoreState("failed");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-[#27292E] pb-4">
        <div>
          <h1 className="text-lg font-medium tracking-tight text-[#F0F1F3]">Developer Studio</h1>
          <p className="mt-1 text-xs text-[#696E78]">
            Read-only static analysis and CI failure triage. Proposed patches are never auto-executed or auto-merged.
          </p>
        </div>
        <div className="flex items-center gap-2">
          {review && (
            <button
              type="button"
              onClick={async () => {
                try {
                  const res = await api.post<Record<string, unknown>>(`/api/v1/developer/reviews/${review.id}/patch`, {
                    expected_base_sha: commitSha,
                    target_branch: "fix/parameterize-query",
                  });
                  setPatchStatus(JSON.stringify(res));
                } catch (e) {
                  setPendingApproval(e instanceof ApprovalRequiredError);
                  setCoreState(e instanceof ApprovalRequiredError ? "awaiting_approval" : "failed");
                  setPatchStatus(e instanceof Error ? e.message : "Blocked by policy");
                }
              }}
              className="inline-flex items-center gap-1.5 rounded-md border border-[#E1B36A]/30 bg-[#17181B] px-3 py-1.5 text-xs text-[#E1B36A] transition-colors hover:bg-[#202126]"
            >
              <ShieldAlert className="h-3.5 w-3.5" />
              Test patch policy gate
            </button>
          )}
          <button
            type="button"
            disabled={loading}
            onClick={() => void runReview()}
            className="inline-flex items-center gap-1.5 rounded-md bg-[#F0F1F3] px-3.5 py-1.5 text-xs font-medium text-[#0B0C0E] transition-opacity hover:opacity-90 disabled:opacity-40"
          >
            <Play className="h-3.5 w-3.5" />
            {loading ? "Analyzing..." : "Analyze snapshot"}
          </button>
        </div>
      </div>

      {error && <p role="alert" className="text-xs text-[#E27D83]">{error}</p>}
      {pendingApproval && <Link to="/app/trust" className="text-xs text-[#E1B36A] underline">Review the pending patch approval</Link>}
      {/* IDE-style code container */}
      <div className="overflow-hidden rounded-lg border border-[#27292E] bg-[#111214]">
        <div className="grid gap-2 border-b border-[#27292E] bg-[#17181B]/60 px-4 py-2.5 sm:grid-cols-3">
          <input
            aria-label="Repository"
            value={repoName}
            onChange={(e) => setRepoName(e.target.value)}
            className="rounded border border-[#27292E] bg-[#0B0C0E] px-2.5 py-1 text-xs text-[#F0F1F3]"
          />
          <input
            aria-label="Commit SHA"
            value={commitSha}
            onChange={(e) => setCommitSha(e.target.value)}
            className="rounded border border-[#27292E] bg-[#0B0C0E] px-2.5 py-1 font-mono text-xs text-[#A0A4AD]"
          />
          <input
            aria-label="File path"
            value={filePath}
            onChange={(e) => setFilePath(e.target.value)}
            className="rounded border border-[#27292E] bg-[#0B0C0E] px-2.5 py-1 font-mono text-xs text-[#F0F1F3]"
          />
        </div>

        <div className="bg-[#0B0C0E]">
          <Suspense fallback={<div className="p-6 font-mono text-xs text-[#696E78]">Loading code editor...</div>}>
            <MonacoEditor
              height="260px"
              language="python"
              theme="vs-dark"
              value={codeText}
              onChange={(val) => setCodeText(val || "")}
              options={{ minimap: { enabled: false }, fontSize: 12, scrollBeyondLastLine: false, padding: { top: 12 } }}
            />
          </Suspense>
        </div>

        <div className="border-t border-[#27292E] px-4 py-2.5">
          <label className="mb-1 block text-[11px] text-[#696E78]">CI log excerpt</label>
          <input
            value={ciLog}
            onChange={(e) => setCiLog(e.target.value)}
            placeholder="Optional CI failure output..."
            className="w-full rounded border border-[#27292E] bg-[#0B0C0E] px-3 py-1.5 font-mono text-xs text-[#A0A4AD]"
          />
          {patchStatus && <p className="mt-2 font-mono text-xs text-[#E1B36A]">{patchStatus}</p>}
        </div>
      </div>

      {/* Review Artifacts */}
      {review && (
        <SurfacePanel
          title="Review Findings"
          subtitle="Suggestions only — repository files are never mutated automatically"
          action={
            <div className="flex items-center gap-2">
              <div className="flex items-center gap-1 rounded-md border border-[#27292E] bg-[#0B0C0E] p-0.5 text-xs">
                {(["findings", "diff", "tests"] as const).map((tab) => (
                  <button
                    key={tab}
                    type="button"
                    onClick={() => setActiveTab(tab)}
                    className={`rounded px-2.5 py-1 capitalize transition-colors ${
                      activeTab === tab ? "bg-[#202126] text-[#F0F1F3]" : "text-[#696E78] hover:text-[#A0A4AD]"
                    }`}
                  >
                    {tab}
                  </button>
                ))}
              </div>
              <StatusPill value={String(review.status)} />
            </div>
          }
          noPadding={activeTab === "findings"}
        >
          {activeTab === "findings" && (
            <div className="divide-y divide-[#27292E] text-xs">
              {((review.findings as Array<Record<string, unknown>>) || []).map((f, idx) => (
                <div key={idx} className="px-5 py-3.5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-medium text-[#F0F1F3]">{String(f.title)}</span>
                    <div className="flex items-center gap-2">
                      <StatusPill value={String(f.severity)} />
                      <StatusPill value={f.line_verified ? "verified" : "unverified"} />
                    </div>
                  </div>
                  <p className="mt-1 font-mono text-[11px] text-[#81B4E8]">
                    {String(f.file_path)}:{String(f.line_start)}@{String(f.commit_sha)} — {String(f.excerpt)}
                  </p>
                  {Boolean(f.remediation) && <p className="mt-1.5 text-[#A0A4AD]">{String(f.remediation)}</p>}
                </div>
              ))}
            </div>
          )}

          {activeTab === "diff" && (
            <pre className="overflow-auto rounded-md border border-[#27292E] bg-[#0B0C0E] p-3.5 font-mono text-xs text-[#70C69B]">
              {String(review.proposed_patch || "No patch diff generated.")}
            </pre>
          )}

          {activeTab === "tests" && (
            <div className="space-y-2.5 text-xs">
              {((review.suggested_tests as Array<Record<string, unknown>>) || []).map((t, idx) => (
                <div key={idx} className="rounded-md border border-[#27292E] bg-[#0B0C0E] p-3">
                  <div className="font-mono text-[#9B8AFB]">{String(t.name)}</div>
                  <p className="mt-1 text-[#A0A4AD]">{String(t.description)}</p>
                </div>
              ))}
            </div>
          )}
        </SurfacePanel>
      )}
    </div>
  );
};

export default DeveloperStudioPage;
