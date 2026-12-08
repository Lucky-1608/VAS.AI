# Requirements Traceability Matrix (`docs/REQUIREMENTS_TRACEABILITY.md`)

Maps every AI Agents Hackathon requirement (Themes 1–11; Theme 12 excluded) to VAS OS modules, APIs, UI workspaces, acceptance tests, and observed verification status.

| ID | Theme | Requirement | Backend Module / API | Frontend Workspace | Acceptance Test(s) | Status |
|---|---|---|---|---|---|---|
| CMN-01 | Common | Goal -> structured editable plan -> step-by-step execution -> result | `vas_core.runtime`, `/api/v1/goals`, `/api/v1/runs` | Command Center | `tests/test_runtime_and_multiagent.py` | tested |
| CMN-02 | Common | >= 2 real tools (4 built-in local) with dynamic selection & visible trace | `vas_core.tools`, `/api/v1/tools` | Command Center / Integration Hub | `tests/test_tools_and_mcp.py` | tested |
| CMN-03 | Common | Failure/uncertainty handling & approval for risky actions | `vas_core.security`, `/api/v1/approvals` | Trust Center | `tests/test_tools_and_mcp.py` | tested |
| T01-01 | Theme 1 | Editable goal plan (versioned DAG, cycle/missing-dep rejection) | `vas_core.runtime.planner` | Command Center | `tests/test_runtime_and_multiagent.py` | tested |
| T01-02 | Theme 1 | Durable step state machine, ordering, worker lease restart recovery | `vas_core.runtime.executor`, `apps/worker` | Command Center | `tests/test_runtime_and_multiagent.py` | tested |
| T01-03 | Theme 1 | Bounded retries, replanning, task history, rerun, SSE cursor replay | `vas_core.runtime.executor` | Command Center | `tests/test_runtime_and_multiagent.py` | tested |
| T02-01 | Theme 2 | >= 3 real tools with Pydantic schemas (`document_search`, `task_db_lookup`, `safe_calculator`, `task_mutate`) | `vas_core.tools.builtin` | Integration Hub | `tests/test_tools_and_mcp.py` | tested |
| T02-02 | Theme 2 | Model dynamic tool selection, validation, redacted logs | `vas_core.tools.executor` | Integration Hub | `tests/test_tools_and_mcp.py` | tested |
| T02-03 | Theme 2 | MCP client/server contracts, allowlisted REST, API error/limit/empty handling | `vas_core.tools.mcp`, `vas_core.models` | Integration Hub / System Monitor | `tests/test_tools_and_mcp.py`, `tests/test_model_gateway.py` | tested |
| T03-01 | Theme 3 | >= 3 distinct reasoning roles (Planner, Specialist, Reviewer, Researcher) | `vas_core.agents.roster` | Agent Studio | `tests/test_runtime_and_multiagent.py` | tested |
| T03-02 | Theme 3 | Typed orchestrator handoffs, attributed outputs, critique/revision loop | `vas_core.agents.orchestrator` | Agent Studio | `tests/test_runtime_and_multiagent.py` | tested |
| T03-03 | Theme 3 | Bounded turns, budgets, denied-tool enforcement, baseline comparison | `vas_core.agents.orchestrator` | Agent Studio | `tests/test_runtime_and_multiagent.py` | tested |
| T04-01 | Theme 4 | Sub-question decomposition & >= 2 real source types (uploaded docs + curated/public) | `vas_core.domains.research` | Research Lab | `tests/test_domains_all.py` | tested |
| T04-02 | Theme 4 | Citation validation against excerpts & contradiction detection | `vas_core.domains.research` | Research Lab | `tests/test_domains_all.py` | tested |
| T04-03 | Theme 4 | Structured report, follow-up session, Markdown/HTML export | `vas_core.domains.research` | Research Lab | `tests/test_domains_all.py` | tested |
| T05-01 | Theme 5 | Real code snapshot / diff / CI log ingestion with secret redaction | `vas_core.domains.developer` | Developer Studio | `tests/test_domains_all.py` | tested |
| T05-02 | Theme 5 | File/line-verified findings, test suggestions, stale base detection | `vas_core.domains.developer` | Developer Studio | `tests/test_domains_all.py` | tested |
| T05-03 | Theme 5 | No auto-run/merge; writes blocked without exact approval & in public demo | `vas_core.domains.developer`, `vas_core.security` | Developer Studio / Trust Center | `tests/test_domains_all.py` | tested |
| T06-01 | Theme 6 | Versioned agency onboarding workflow & signed idempotent HMAC webhook | `vas_core.domains.automation` | Automation Studio | `tests/test_domains_all.py` | tested |
| T06-02 | Theme 6 | Structured extraction, JWT role enforcement, manager approval & escalation | `vas_core.domains.automation` | Automation Studio | `tests/test_domains_all.py` | tested |
| T06-03 | Theme 6 | DB-derived status dashboard counters & failure recovery | `vas_core.domains.automation` | Automation Studio | `tests/test_domains_all.py` | tested |
| T07-01 | Theme 7 | User-scoped long-term memory with provenance, view/edit/delete & isolation | `vas_core.domains.personal` | Personal Workspace | `tests/test_domains_all.py` | tested |
| T07-02 | Theme 7 | Tasks & progress-adaptive morning briefing using >= 2 real tools | `vas_core.domains.personal` | Personal Workspace | `tests/test_domains_all.py` | tested |
| T07-03 | Theme 7 | Durable timezone-aware proactive reminders with opt-in & deduplication | `vas_core.domains.personal` | Personal Workspace | `tests/test_domains_all.py` | tested |
| T08-01 | Theme 8 | Isolated persisted synthetic store (customers, orders, products, policies, tickets, leads) | `vas_core.domains.support` | Customer Operations | `tests/test_domains_all.py` | tested |
| T08-02 | Theme 8 | Customer auth isolation (blocks IDOR), policy answers, refund approval gating | `vas_core.domains.support` | Customer Operations | `tests/test_domains_all.py` | tested |
| T08-03 | Theme 8 | Escalation handover summary, ticket tracking, DB-derived staff metrics | `vas_core.domains.support` | Customer Operations | `tests/test_domains_all.py` | tested |
| T09-01 | Theme 9 | Real CSV upload/profiling & visible read-only SQL/calculation | `vas_core.domains.analytics` | Analytics Studio | `tests/test_domains_all.py` | tested |
| T09-02 | Theme 9 | SQLGlot AST + DuckDB `enable_external_access=false` guard & formula-safe CSV export | `vas_core.domains.analytics` | Analytics Studio | `tests/test_domains_all.py` | tested |
| T09-03 | Theme 9 | Validated Recharts spec + table + explanation + ambiguity clarification | `vas_core.domains.analytics` | Analytics Studio | `tests/test_domains_all.py` | tested |
| T10-01 | Theme 10 | Deterministic risk levels (`low`/`medium`/`high`/`forbidden`) & shortcut blocking | `vas_core.security.policy` | Trust Center | `tests/test_tools_and_mcp.py` | tested |
| T10-02 | Theme 10 | Single-use payload-hash approvals, replay/tamper/expiry/cross-tenant blocking | `vas_core.security.approvals` | Trust Center | `tests/test_tools_and_mcp.py` | tested |
| T10-03 | Theme 10 | Tamper-evident evidence receipts, stop control, prompt-injection defense & SECURITY.md | `vas_core.security` | Trust Center | `tests/test_tools_and_mcp.py`, `tests/test_foundation_and_auth.py` | tested |
| T11-01 | Theme 11 | Real non-text uploads (PDF/PNG/JPEG/Markdown) with signature check & extraction | `vas_core.domains.multimodal` | Multimodal Center | `tests/test_domains_all.py` | tested |
| T11-02 | Theme 11 | Editable StructuredIntent confirmation -> 3 real tools under policy | `vas_core.domains.multimodal` | Multimodal Center | `tests/test_domains_all.py` | tested |
| T11-03 | Theme 11 | Browser push-to-talk/TTS controls with reliable text fallback & delete control | `vas_core.domains.multimodal`, `apps/web` | Multimodal Center | `tests/test_domains_all.py`, `npm run build` | tested |
| SUB-01 | Submission | Problem, solution, architecture, demo script, matrix, limitations, deployment docs | `README.md`, `docs/HACKATHON_READINESS_REPORT.md`, `docs/HACKATHON_REQUIREMENTS_MATRIX.md`, `docs/PROBLEM_STATEMENT.md`, `docs/SOLUTION_DESCRIPTION.md` | — | Verified files & acceptance tests | tested |
