# VAS — AI Task Automation with Human Approval

VAS helps an operations team turn a brief into an editable plan. Before a task is written, the reviewer can see the proposed change, correct it, approve it or reject it. The run timeline and saved task list show what actually happened.

**Hackathon focus · Theme 10, Human-in-the-Loop & Safe Agents**

Open **Try Demo** for an isolated guest workspace. In Command Center, enter an operations brief and select **Plan**. Add an **Approval step**, edit **Task to save after approval**, save the plan, and execute it. Follow **Review the pending action** to inspect the exact task. After approving, choose **View saved tasks**. Repeat with a different title to try rejection or press **Stop** during a run.

The planner shows its provider and model. Selecting the offline fixture runs the real workflow and database writes with a scripted plan. A live model requires an operator-configured backend provider.

[Four-minute judging walkthrough](docs/DEMO_SCRIPT.md) · [Deployment](docs/DEPLOYMENT.md) · [Test evidence and limitations](docs/IMPLEMENTATION_STATUS.md)

---

## Table of Contents
1. [Problem Statement](#1-problem-statement)
2. [Solution Description](#2-solution-description)
3. [Theme 3: Multi-Agent Collaboration (Deep Dive)](#3-theme-3-multi-agent-collaboration-deep-dive)
4. [Mandatory Agent Capabilities Checklist](#4-mandatory-agent-capabilities-checklist)
5. [Agent Architecture & Hand-off Diagram](#5-agent-architecture--hand-off-diagram)
6. [Assignment Tech Stack & Platform Mapping](#6-assignment-tech-stack--platform-mapping)
7. [Implemented Features & Workspaces](#7-implemented-features--workspaces)
8. [Agent Roles (42-Role Registry)](#8-agent-roles-42-role-registry)
9. [Real Tool Integrations](#9-real-tool-integrations)
10. [AI Integration & Secret Hygiene](#10-ai-integration--secret-hygiene)
11. [Project Setup & Local Execution](#11-project-setup--local-execution)
12. [Testing & API Verification](#12-testing--api-verification)
13. [Deployment & Submission Artifacts](#13-deployment--submission-artifacts)
14. [Security Considerations](#14-security-considerations)
15. [Known Limitations](#15-known-limitations)

---

## 1. Problem Statement

Complex knowledge, engineering, and operational work is rarely completed well by a single person—or a single AI prompt. Today's AI assistants suffer from five compounding problems:

1. **Single-Prompt Limitations**: Asking one monolithic prompt to research, calculate, draft, critique, and verify produces shallow reasoning, context dilution, and self-grading blind spots.
2. **Fragmented Tools**: Planning, research, analytics, code review, workflows, and personal scheduling live in disconnected applications.
3. **Opaque Execution**: Most AI tools hide *which* agent acted, *which* tools ran, *what* arguments were sent, and *what* observations came back.
4. **Brittle Error Handling**: Standard LLM wrappers cannot decompose dependencies, recover from tool failures, or bound infinite revision loops.
5. **Unsafe Autonomy**: Unconstrained writes, auto-merged code, unapproved external messages, and prompt-injected memory create severe operational risks.

See [docs/PROBLEM_STATEMENT.md](docs/PROBLEM_STATEMENT.md) for the complete problem analysis and target personas.

---

## 2. Solution Description

**VAS** unifies planning, multi-agent collaboration, real tool execution, memory, and deterministic safety behind **one unified intelligence (`VASBrain`)** and a shared runtime (`packages/vas_core`):

- **One Unified Brain (`VASBrain`)**: Dynamically routes every user goal across six execution modes (`direct`, `conversational`, `single_agent`, `multi_agent`, `workflow`, `proactive`) in `packages/vas_core/brain/central.py`.
- **Specialist Multi-Agent Collaboration**: Splits complex goals across distinct **Planner**, **Specialist / Worker**, and **Reviewer** agents (`packages/vas_core/agents/orchestrator.py`) with typed database-persisted handoffs, critique/revision loops, and a strict `max_turns` cap.
- **Editable Structured DAG Plans**: Lets users inspect, modify, approve, stop, or rerun dependency graphs before execution (`packages/vas_core/runtime/`).
- **Real Schema-Validated Tools**: Executes real SQL lookups, AST-safe arithmetic, full-text document search, allowlisted HTTPS requests, and MCP tools (`packages/vas_core/tools/`).
- **Deterministic Policy & Approval Boundary**: Classifies every tool call (`low`, `medium`, `high`, `forbidden`), enforces single-use SHA-256 payload-hash-bound human approvals on medium/high-risk actions, and records hash-chained verification receipts (`packages/vas_core/security/`).
- **Visible Step-by-Step UI Traces**: Streams live plans, agent handoffs, redacted tool arguments, tool observations, and review outcomes to the React UI via Server-Sent Events (SSE).

See [docs/SOLUTION_DESCRIPTION.md](docs/SOLUTION_DESCRIPTION.md) for the full technical design.

---

## 3. Theme 3: Multi-Agent Collaboration (Deep Dive)

### Why Splitting Work Across Specialist Agents Improves Quality
A single LLM prompt trying to plan, gather data, write a deliverable, and evaluate its own accuracy suffers from **role confusion** and **confirmation bias**. By splitting work across independent agents with separate system instructions, tool scopes, and persisted artifacts:
- **Focused Context**: Each agent receives only the instructions and inputs relevant to its stage (criteria definition vs. tool execution vs. adversarial audit).
- **Independent Verification**: The **Reviewer** evaluates the **Specialist's** draft against the **Planner's** original acceptance criteria rather than grading its own output.
- **Least-Privilege Tooling**: Deterministic policy rules can deny write/execution tools to an agent role (e.g., blocking a Reviewer from mutating state) while allowing read/verify tools for the Specialist.

### Specialist Agent Roles
| Role | Registry ID | Responsibility | Output Produced |
| :--- | :--- | :--- | :--- |
| **Planner Agent** | `planner` | Decomposes the user goal into verifiable acceptance criteria and a structured execution brief. | `planner_brief` artifact + acceptance criteria list |
| **Specialist / Worker Agent** | `specialist` / `business_automation` | Executes the brief using real tools (`document_search`, `safe_calculator`, `task_db_lookup`, or business workflow automation) and produces a grounded draft. | Grounded draft artifact + tool invocation traces |
| **Reviewer Agent** | `reviewer` | Audits the Specialist's draft against every Planner criterion, checks numeric/tool grounding, and either approves or issues a structured critique. | Review verdict (`approved` / `needs_revision`) + critique notes |

*(In addition to these core collaboration roles, VAS maintains a 42-role `AgentRegistry` in [packages/vas_core/agents/roster.py](packages/vas_core/agents/roster.py) for domain-specific delegation.)*

### Orchestrator, Hand-offs, Critique Loop & Turn Limit
Implemented in `MultiAgentOrchestrator.execute_collaborative_goal` ([packages/vas_core/agents/orchestrator.py](packages/vas_core/agents/orchestrator.py)):
1. **Typed Hand-off Mechanism**: Every transition (`Planner → Specialist → Reviewer → [Revision]`) is persisted as an `AgentRun` and a `HandoffRecord` in the database, linking source role, target role, turn index, and artifact payload.
2. **Review & Critique Loop**: When the Reviewer detects missing criteria or defects, it rejects the draft with actionable feedback and hands control back to the Specialist for targeted revision, followed by a fresh Reviewer pass.
3. **Hard Turn Limit (`max_turns`)**: `execute_collaborative_goal(..., max_turns=6)` enforces a strict upper bound on total agent turns. If a task does not converge within `max_turns`, the orchestrator halts cleanly, marks `escalated=True`, and surfaces the state to the user—preventing infinite loops.
4. **Per-Agent UI Attribution**: **Agent Studio** (`apps/web/`) renders a live React Flow (`@xyflow/react`) handoff graph and per-agent timeline clearly showing **which agent produced which output**, what tools each agent called, and how many turns/revisions occurred.

---

## 4. Mandatory Agent Capabilities Checklist

| Mandatory Capability | How VAS Implements It |
| :--- | :--- |
| **1. Goal → Plan → Step-by-Step Execution → Result** | Users enter a natural-language goal in Command Center or Agent Studio. `VASBrain` & `StructuredDAGPlanner` produce an editable step-by-step DAG plan, execute nodes via `RunExecutor` and the durable background worker (`apps/worker`), and return a verified result. |
| **2. At Least Two Real Tools** | VAS provides **7+ real tools** (`safe_calculator`, `document_search`, `task_db_lookup`, `calendar_lookup`, `task_mutate`, `calendar_schedule`, `http_get_allowlisted`) plus **MCP Client/Server adapters**—all backed by real SQL queries, AST evaluation, and SSRF-hardened HTTP. |
| **3. Visible Step-by-Step Trace in UI** | The UI displays live SSE-streamed execution traces showing the agent plan, active agent role, redacted tool inputs, raw tool observations, retry attempts, and final verification receipts. |
| **4. Error & Uncertainty Handling** | `ModelGateway` automatically retries and falls back (`OracleOllamaProvider` → local Ollama → offline `fake` provider); DAG steps support retries and replanning; uncertain or blocked runs are honestly labeled `unverified`, `blocked`, or `uncertain`, and ambiguous queries prompt the user for clarification. |
| **5. User Approval for Risky / Irreversible Actions** | `PolicyEngine` deterministically classifies actions (`low`, `medium`, `high`, `forbidden`). Medium/high-risk actions (e.g., `task_mutate`, `calendar_schedule`, workflow approvals, repo writes) pause execution and require single-use, SHA-256 payload-hash-bound human approval in the **Trust & Approvals Center** before running. |

---

## 5. Agent Architecture & Hand-off Diagram

```mermaid
flowchart TD
    User["User (Web UI / Voice / Files / API)"] --> API["FastAPI Gateway (/api/v1/* + JWT/Cookie Auth)"]
    API --> Brain["VASBrain (Unified Intent & 6-Mode Router)"]

    Brain --> Ctx["Global Context Engine (User-Scoped Memory, Tasks, Calendar, Docs)"]
    Brain --> Planner["Structured DAG Planner (Schema & Cycle Validator)"]
    Brain --> Orch["Multi-Agent Orchestrator (Planner -> Specialist -> Reviewer, max_turns Cap)"]
    Brain --> Domains["Domain Services (Research, Developer, Automation, Analytics, Multimodal)"]

    Planner --> Runtime["Durable DAG Runtime & Background Worker (Leases, Retries, Replan, Cancel, SSE)"]
    Orch --> Gateway["Universal Model Gateway (Oracle Ollama Primary -> Local/Fallback)"]
    Planner --> Gateway
    Brain --> Gateway

    Runtime --> Policy["Deterministic Policy Engine (Low / Medium / High / Forbidden + SSRF)"]
    Orch --> Policy
    Domains --> Policy

    Policy -->|"Medium / High Risk"| Approval["Human Approval Service (Single-Use, SHA-256 Payload-Bound)"]
    Approval -->|"Approved Once"| Tools["Real Tool Executor (Calculator, Document Search, DB Lookup, Calendar, Task Mutate, MCP, REST)"]
    Policy -->|"Low Risk"| Tools

    Tools --> Verify["Verification & Hash-Chained Evidence Ledger"]
    Verify --> Events["Persistent EventBus & SSE Stream"]
    Events --> User
```

---

## 6. Assignment Tech Stack & Platform Mapping

VAS uses the **"Or any other stack"** flexibility for its backend and AI provider while following every architectural, security, and deployment requirement:

| Layer | Hackathon Options | VAS Implementation |
| :--- | :--- | :--- |
| **Frontend** | React.js, Vite, React Router, Tailwind CSS | **React 18**, **Vite 6**, **React Router**, **Tailwind CSS 4**, TypeScript (strict), TanStack Query, Zustand, React Flow (`@xyflow/react`), Recharts, Monaco Editor, Three.js |
| **Backend** | Node.js/Express or any other stack + JWT + bcrypt + validation | **Python 3.11+ / FastAPI / Uvicorn**, **Pydantic v2** schema validation, **JWT** (`HttpOnly` cookie + Bearer) authentication, **`bcrypt` / PBKDF2** password hashing |
| **Database** | PostgreSQL, SQLite, MongoDB, Supabase, etc. | **PostgreSQL 16 + pgvector** (SQLAlchemy 2.0 async + Alembic migrations) and **SQLite async** (`aiosqlite`) for zero-Docker local dev/testing |
| **Artificial Intelligence** | Gemini / OpenAI / Anthropic / Any Provider (keys in backend env only) | **Universal Model Gateway** (`OracleOllamaProvider` over HTTPS + local Ollama + offline fallback). **All AI API keys live strictly in backend `.env`**—zero keys in frontend code |
| **Agent Layer** | LangChain, LangGraph, Google ADK, or any agent framework | Custom deterministic-boundary **Multi-Agent Orchestrator** (`packages/vas_core/agents/orchestrator.py`), **VASBrain**, and **Durable DAG Runtime** (`packages/vas_core/runtime/`) |
| **Tools & Testing** | VS Code, Git/GitHub, Postman/Bruno | Git/GitHub, **Postman v2.1 Collection** ([docs/api/VAS_Hackathon_Collection.postman_collection.json](docs/api/VAS_Hackathon_Collection.postman_collection.json)), Pytest, Ruff, Vitest |
| **Deployment** | Vercel/Netlify (FE), Render/Railway/Fly.io (BE), Postgres/Neon/Supabase (DB) | Ready manifests: [apps/web/vercel.json](apps/web/vercel.json), [render.yaml](render.yaml), [infra/Dockerfile.api](infra/Dockerfile.api), [infra/Dockerfile.worker](infra/Dockerfile.worker), [infra/docker-compose.yml](infra/docker-compose.yml) |

---

## 7. Implemented Features & Workspaces

- **Command Center**: Unified conversational workspace with restrained 3D Three.js intelligence core (`VasIntelligenceCore`), floating composer, inline Markdown rendering, expandable execution trace inspector, and split-view editable DAG planner.
- **Agent Studio**: Live multi-agent **Planner → Specialist → Reviewer** runner with bounded critique/revision loops, spatial React Flow handoff visualization, per-agent output attribution, and live backend-driven 42-role registry.
- **Integrations Hub**: Dynamic multi-tool function-calling loop (3+ real tools), schema-validated built-in tools, MCP client/server contracts, allowlisted REST adapter, and redacted invocation inspector.
- **Research Lab**: Multi-source synthesis across uploaded documents and reference snapshots, contradiction detection, clickable inline citation Source Inspector, and grounded follow-up Q&A.
- **Developer Studio**: Lazy-loaded Monaco Editor for read-only static PR analysis, line-verified findings, CI failure triage, suggested diffs/tests, and deterministic policy blocking on unapproved repository writes.
- **Automation Studio**: Versioned allowlisted workflow blueprints (Agency Client Onboarding & Invoice PO Cap Validation), idempotency keys, manager RBAC approval queue, and strict no-auto-payment enforcement.
- **Personal Workspace & Memory Manager**: User-isolated long-term memory (with secret and prompt-injection rejection), tasks, timezone-aware durable reminders, and adaptive morning briefings.
- **Analytics Studio**: Read-only CSV ingestion + SQLGlot AST guard + DuckDB execution (`SELECT`-only), statistical anomaly & missing-value scans, and Recharts visualizations.
- **Trust & Approvals Center**: Human-in-the-loop inbox displaying requested operation, responsible agent, target resource, redacted arguments, risk level, expected consequences, and reversibility, paired with a SHA-256 hash-chained evidence ledger.
- **Multimodal Center**: PDF/Markdown/image upload + Web Audio/SpeechRecognition push-to-talk + editable structured intent confirmation before executing tools.
- **Models & Settings**: Live **Oracle — Self-hosted Ollama** management (dynamic `/v1/models` discovery, connection test, latency metrics, CPU-safe concurrency cap, automatic fallback toggle) and accessibility preferences (reduced motion, WebGL toggle).

---

## 8. Agent Roles (42-Role Registry)

VAS defines **42 logical specialist roles** across nine functional categories ([packages/vas_core/agents/roster.py](packages/vas_core/agents/roster.py)), retrieved dynamically at runtime via `GET /api/v1/agents/roster`. VAS honestly distinguishes **LLM reasoning agents** from **deterministic Python software services**:

| Category | Representative Roles | Execution Kind |
| :--- | :--- | :--- |
| **A. Core Intelligence** | Master Orchestrator, Verification Agent / Planning, Execution, Reviewer Agents | Deterministic / Reasoning |
| **B. Tool Intelligence** | Tool Router, MCP Integration / API Integration, Tool Recovery | Deterministic / Reasoning |
| **C. Research & Knowledge** | Web Research, Document Research, Fact Checking, Knowledge Graph, Report Writer | Reasoning |
| **D. Engineering & DevOps** | Code Analysis, Debugging, Test Generation, Code Reviewer, Security Analysis | Reasoning |
| **E. Business Automation** | Document Processing, Business Process, Workflow Builder, Escalation Coordinator | Reasoning / Deterministic |
| **F. Personal & Memory** | Memory Agent, Calendar Agent, Productivity, Goal Management, Proactive Assistant | Reasoning / Deterministic |
| **G. Data Analytics** | Data Processing, SQL Agent, Statistical Analysis, Visualization, Anomaly Detection | Deterministic / Reasoning |
| **H. Safety & Governance** | Risk Assessment, Policy Enforcement, Approval Management, Audit & Compliance | Deterministic |
| **I. Multimodal Intelligence** | Voice Agent, Vision Agent, Document Understanding, Context Fusion | Reasoning / Deterministic |

Full 42-role inventory: [docs/AGENT_INVENTORY.md](docs/AGENT_INVENTORY.md).

---

## 9. Real Tool Integrations

All tools validate inputs and outputs with Pydantic schemas, execute real local DB/AST/file/network operations (never simulated stubs), redact secrets, and record evidence receipts ([packages/vas_core/tools/](packages/vas_core/tools/)):

- `safe_calculator` — Pure AST-allowlisted arithmetic evaluator (zero `eval()`).
- `document_search` — Tenant-scoped full-text search across persisted uploaded artifacts and documents with SHA-256 hashes.
- `task_db_lookup` — Real async SQL query against persisted `PersonalTask` records.
- `calendar_lookup` — Real async SQL query against persisted `CalendarEvent` records.
- `task_mutate` — Medium-risk (`reversible_internal`) task creation/update gated by mandatory human approval.
- `calendar_schedule` — Medium-risk calendar event creation gated by mandatory human approval.
- `http_get_allowlisted` — SSRF-hardened REST adapter allowing only explicit allowlisted HTTPS hosts.
- **MCP Client/Server Adapters** — Least-privilege tool registration and schema validation ([packages/vas_core/tools/mcp.py](packages/vas_core/tools/mcp.py)).

---

## 10. AI Integration & Secret Hygiene

VAS routes inference through a server-side **Universal Model Gateway** ([packages/vas_core/models/gateway.py](packages/vas_core/models/gateway.py)):
- **Preferred Primary Provider**: **Oracle — Self-hosted Ollama** (`OracleOllamaProvider`, [packages/vas_core/models/providers.py](packages/vas_core/models/providers.py)) connecting over TLS HTTPS to an OpenAI-compatible `/v1` endpoint with server-side Bearer authentication, dynamic `GET /v1/models` model discovery, streaming, structured JSON validation/repair, `reasoning_effort="none"` optimization for thinking-family models (verified live with **`qwen3.6:35b`**), and conservative CPU concurrency limiting (`VAS_ORACLE_MAX_CONCURRENCY=1`).
- **Provider selection**: Configure a live provider on the backend. Select `fake` explicitly for scripted offline testing. Live provider failures are surfaced to the application.
- **Zero Client-Side Secrets**: API keys exist exclusively in backend environment variables—never in `apps/web/`, Vite `VITE_*` variables, browser storage, or logs.

---

## 11. Project Setup & Local Execution

### Prerequisites
- Python `3.11+` (`uv` or `pip`)
- Node.js `20+` and `npm`
- Optional: Docker Desktop for PostgreSQL 16 + pgvector

### Step 1: Install Dependencies
```powershell
# Backend
uv venv .venv
.\.venv\Scripts\Activate.ps1
uv pip install -e ".[dev]"

# Frontend
cd apps/web
npm install
```

### Step 2: Configure Backend Environment Variables
Copy `.env.example` to `.env` (`.env` is gitignored) and configure your backend secrets:
```powershell
Copy-Item .env.example .env
```
Key backend-only variables:
- `ORACLE_OLLAMA_BASE_URL` — HTTPS base URL of your self-hosted Ollama `/v1` endpoint
- `ORACLE_OLLAMA_API_KEY` — Server-side Bearer API key (leave empty to use local fallback)
- `ORACLE_OLLAMA_MODEL` — Optional explicit model ID (leave blank for automatic `/v1/models` discovery)
- `VAS_PRIMARY_PROVIDER=oracle_ollama`
- `VAS_FALLBACK_ENABLED=true`
- `VAS_DATABASE_URL` — Set `sqlite+aiosqlite:///./data/vas_dev.db` for local development, or `postgresql+asyncpg://...` for PostgreSQL

### Step 3: Initialize Database
**Local SQLite (Zero-Docker Quickstart)** — tables and demo seed data initialize automatically on startup, or manually via:
```powershell
.\.venv\Scripts\python.exe -m vas_core.db.seed
```
**PostgreSQL 16 + pgvector (Production / Docker Compose)**:
```powershell
# Configure VAS_DATABASE_URL for your running PostgreSQL instance.
.\.venv\Scripts\alembic.exe -c infra/alembic.ini upgrade head
.\.venv\Scripts\python.exe -m vas_core.db.seed
```

### Step 4: Start Backend, Worker & Frontend
```powershell
# Terminal 1 — FastAPI API Server (http://127.0.0.1:8000)
.\.venv\Scripts\uvicorn.exe apps.api.main:app --host 127.0.0.1 --port 8000 --reload

# Terminal 2 — Durable Background Worker
.\.venv\Scripts\python.exe -m apps.worker.main

# Terminal 3 — Vite React Frontend (http://127.0.0.1:5173)
cd apps/web
npm run dev -- --host 127.0.0.1 --port 5173
```

Local demo accounts (tenant `demo-alpha`):
- Admin: `admin@demo.local` / `AdminPass123!`
- Manager: `manager@demo.local` / `ManagerPass123!`
- Member: `member@demo.local` / `MemberPass123!`

---

## 12. Testing & API Verification

```powershell
# Backend lint + full unit, security, domain, Oracle, and hackathon acceptance suites
.\.venv\Scripts\ruff.exe check packages apps tests evaluations
.\.venv\Scripts\pytest.exe -v

# Frontend unit & accessibility tests + strict TypeScript check + production build
cd apps/web
npm test
npm run build
```

API Testing Collection (Postman v2.1):
- Collection: [docs/api/VAS_Hackathon_Collection.postman_collection.json](docs/api/VAS_Hackathon_Collection.postman_collection.json)
- Sanitized Environment: [docs/api/VAS_Local.postman_environment.json](docs/api/VAS_Local.postman_environment.json)

---

## 13. Deployment & Submission Artifacts

### Deployment Instructions
VAS is packaged for independent deployment without vendor lock-in:
- **Frontend (Vercel / Netlify)**: Deploy `apps/web` using [apps/web/vercel.json](apps/web/vercel.json) (`npm run build`, output `dist`, set `VITE_API_BASE_URL` to your deployed HTTPS FastAPI backend URL — never put AI keys in `VITE_*`).
- **Backend + Worker + PostgreSQL (Render / Railway / Fly.io)**: Deploy from [render.yaml](render.yaml) or [infra/Dockerfile.api](infra/Dockerfile.api) + [infra/Dockerfile.worker](infra/Dockerfile.worker) with `VAS_DATABASE_URL`, `VAS_JWT_SECRET`, `VAS_CORS_ORIGINS`, `ORACLE_OLLAMA_BASE_URL`, and `ORACLE_OLLAMA_API_KEY` injected as encrypted platform secrets.
- Full deployment guide: [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

### Deployed Application Link
- **Status**: *Pending operator deployment authorization.* Ready-to-deploy production manifests ([apps/web/vercel.json](apps/web/vercel.json), [render.yaml](render.yaml), `infra/Dockerfile.*`) and production builds are verified locally; no public cloud resources were provisioned without explicit user authorization.

### Demo Video (3–5 Minutes)
- **Status**: *Pending manual recording/upload.* Complete 3–5 minute timed demo script and verification checklist covering the application's features, agent plans, tool calls, and multi-agent collaboration workflow are ready in [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md) and [docs/DEMO_CHECKLIST.md](docs/DEMO_CHECKLIST.md).

---

## 14. Security Considerations

- **Deterministic Security Boundary**: Authorization, tenant isolation, risk classification, SSRF/private-IP blocking, SQL AST read-only guards, and approval enforcement run in deterministic Python code—never delegated to LLM prompts.
- **Anti-Bypass Approvals**: Medium/high-risk tool calls require persisted single-use approvals bound to exact SHA-256 argument hashes and policy versions; caller-supplied `confirmed=true` shortcuts are rejected.
- **Untrusted Data Isolation**: Uploaded files, web pages, CSV rows, and tool outputs are treated strictly as data; prompt-injection attempts and suspected API keys are blocked from persisting to user memory.
- **Secret Hygiene**: Zero AI API keys appear in `apps/web/src`, `apps/web/dist`, browser `localStorage`/`sessionStorage`, or `.env.example`.

See [docs/SECURITY.md](docs/SECURITY.md) for the full threat model.

---

## 15. Known Limitations

- **Database verification**: PostgreSQL 16 and SQLite were tested locally. Hosted deployment status is tracked separately.
- **Public Cloud URL & Video Upload**: Deployment to external cloud hosting and public demo video hosting require operator account sign-in/authorization and are intentionally not fabricated.
- **Local Voice / OCR Weights**: Browser Web Speech API works out of the box with editable text fallback; optional local Whisper/Tesseract OCR binaries are not bundled in the default Python virtualenv.

See [docs/KNOWN_LIMITATIONS.md](docs/KNOWN_LIMITATIONS.md) and [docs/HACKATHON_READINESS_REPORT.md](docs/HACKATHON_READINESS_REPORT.md).
