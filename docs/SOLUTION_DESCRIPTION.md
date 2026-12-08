# VAS — Solution Description

## 1. What VAS Does

**VAS (Autonomous Multi-Agent Intelligence Platform)** is a unified, greenfield intelligent workspace built around one core principle: **the user talks to one assistant, while a deterministic orchestration and safety runtime coordinates planning, specialist agents, real tools, memory, and human approvals underneath.**

VAS covers ten selected AI Agents Hackathon themes (**Themes 1, 2, 3, 4, 5, 6, 7, 9, 10, and 11**) and explicitly excludes Theme 8 (Customer Support & Sales) and Theme 12 (Social Good).

## 2. Implemented Agents & Deterministic Services

VAS models **42 logical specialist roles** (`packages/vas_core/agents/roster.py`), retrieved dynamically by the frontend from `GET /api/v1/agents/roster`. Rather than wrapping deterministic logic in artificial LLM personas, VAS explicitly labels each role as either:
- **`reasoning_agent`**: Activated on demand for planning, synthesis, specialist execution, multi-agent critique, technical research, code review, or multimodal reasoning (e.g., `planner`, `specialist`, `reviewer`, `document_research`, `code_reviewer`).
- **`deterministic_service`**: Implemented in auditable Python code for safety-critical or exact tasks (`master_orchestrator`, `policy_enforcement`, `approval_management`, `verification`, `tool_router`, `sql_agent` AST guard, `audit_compliance`).

## 3. Real Tool Integrations

All tools execute real local database, file, AST, or allowlisted HTTP operations behind Pydantic input/output validation (`packages/vas_core/tools/`):
- `safe_calculator`: Pure AST-allowlisted arithmetic evaluator (no `eval()`).
- `document_search`: Tenant-scoped search across persisted uploaded documents and artifacts.
- `task_db_lookup` & `calendar_lookup`: Real async database queries over persisted tasks and calendar events.
- `task_mutate` & `calendar_schedule`: Reversible internal write tools strictly gated behind single-use human approvals.
- `http_get_allowlisted`: SSRF-protected REST client blocking private/link-local/metadata IP ranges.
- **MCP Client/Server Registry**: Least-privilege tool discovery and schema enforcement (`packages/vas_core/tools/mcp.py`).

## 4. AI Integration (Oracle Cloud Self-Hosted Ollama + Resilient Fallback)

All model calls route through the backend-only **Universal Model Gateway** (`packages/vas_core/models/gateway.py`):
- **Primary Provider**: `OracleOllamaProvider` (`packages/vas_core/models/providers.py`) connects over HTTPS to `https://jarvis-ollama-in.duckdns.org/v1` using a server-side Bearer key from `.env`. It dynamically discovers hosted models via `GET /v1/models` (live-verified discovering **`qwen3.6:35b`**), supports chat, streaming, and JSON schema validation/repair, passes `reasoning_effort="none"` to prevent thinking-token exhaustion on Qwen3 models, and enforces conservative CPU concurrency (`max_concurrency=1`).
- **Fallback & Offline Resilience**: Automatically falls back to local Ollama or the deterministic offline fixture provider when remote providers are unconfigured or unreachable, with circuit breakers, RPM caps, and bounded exponential backoff.

## 5. Multi-Agent Collaboration

`MultiAgentOrchestrator` (`packages/vas_core/agents/orchestrator.py`) coordinates distinct **Planner → Specialist → Reviewer** turns inside one central runtime:
1. **Planner** decomposes the user goal and selects authorized tools.
2. **Specialist** executes real tools and drafts an evidence-backed deliverable.
3. **Reviewer** independently checks the draft against observations and criteria, returning either `accept` or `revise` with explicit defect notes.
4. On `revise`, control hands back to Specialist within a strict `max_turns` cap (preventing infinite loops), and every handoff is persisted to `agent_runs` and `handoff_records` and rendered live in Agent Studio.

## 6. Autonomous Plan Execution & Recovery

`PlannerService` (`packages/vas_core/runtime/planner.py`) generates schema-validated, cycle-checked DAG plans tailored to the user's goal and actor-allowed tools, surfacing `clarifications_needed` when requests are ambiguous. Users can inspect and edit plans (creating versioned `PlanVersion` rows) before execution. `RunExecutor` (`packages/vas_core/runtime/executor.py`) executes steps in topological dependency order with bounded retries, controlled replanning on transient step failure, approval pauses, run cancellation (`POST /api/v1/runs/{id}/cancel`), fresh reruns, and cursor-based SSE replay.

## 7. User-Isolated Memory

`PersonalWorkspaceService` (`packages/vas_core/domains/personal.py`) stores user-confirmed preferences, goals, facts, and progress scoped strictly by `(tenant_id, user_id)`. Suspected credentials and prompt-injection payloads are deterministically blocked (`HTTP 403`), and users can inspect, edit, or delete every entry in the Memory Manager.

## 8. Human-in-the-Loop Approvals & Verification

`PolicyEngine` (`packages/vas_core/security/policy.py`) and `ApprovalService` (`packages/vas_core/security/approvals.py`) classify every tool call into `low`, `medium`, `high`, or `forbidden`. Medium- and high-risk operations pause and create a persisted `ApprovalRequest` displaying the requested operation, responsible agent, target resource, redacted arguments, risk level, expected consequences, and reversibility. Approvals are bound to an exact SHA-256 payload hash, expire automatically, cannot be bypassed via `confirmed=true`, and are consumed atomically once. Every executed operation records a hash-chained `EvidenceReceipt` verifiable via `GET /api/v1/evidence`.

## 9. How All Ten Selected Themes Are Addressed

1. **Theme 1 (Autonomous Task Agents)**: Editable versioned DAG plans, dependency execution, retries/replan, pause/resume, cancel/rerun, SSE trace replay.
2. **Theme 2 (Tool-Using & API Agents)**: Dynamic 3+ real-tool loop, Pydantic I/O validation, MCP & allowlisted REST adapters, redacted tool inspector.
3. **Theme 3 (Multi-Agent Collaboration)**: Planner → Specialist → Reviewer handoffs, critique/revision loop, baseline comparison, interactive React Flow handoff graph.
4. **Theme 4 (Research & Knowledge)**: Multi-source synthesis, contradiction detection, clickable inline citation Source Inspector, grounded follow-ups.
5. **Theme 5 (Coding & DevOps)**: Lazy Monaco Editor, read-only static PR review with line-verified findings, CI triage, diff/test suggestions, policy-blocked writes.
6. **Theme 6 (Workflow Automation)**: Versioned allowlisted workflows (client onboarding & invoice PO cap checks), idempotency keys, manager RBAC queue, escalation.
7. **Theme 7 (Personal Assistant)**: User-scoped memory, tasks, timezone-aware reminders, adaptive daily briefings.
8. **Theme 9 (Data & Analytics)**: CSV ingestion, SQLGlot AST read-only guard (`SELECT`-only), DuckDB execution, statistical anomaly detection, Recharts output.
9. **Theme 10 (Human-in-the-Loop & Safety)**: Deterministic policy boundary, single-use payload-bound approvals, rejection/cancellation enforcement, hash-chained evidence receipts.
10. **Theme 11 (Voice & Multimodal)**: PDF/Markdown/image ingestion, browser voice capture with editable text fallback, editable intent confirmation before tool execution.
