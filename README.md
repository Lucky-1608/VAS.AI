# VAS — Autonomous Multi-Agent Intelligence Platform

> **Quiet intelligence. Visible capability. Precise execution.**  
> An independent, greenfield, multimodal autonomous multi-agent intelligence platform covering **AI Agents Hackathon Themes 1, 2, 3, 4, 5, 6, 7, 9, 10, and 11** (**Themes 8 and 12 explicitly excluded**).

---

## 1. Project Overview

**VAS** is a unified autonomous multi-agent assistant built as a modular monolith + durable background worker monorepo. Users interact with **one unified intelligence (`VASBrain`)** through a calm, Linear/Raycast-inspired workspace. Behind the scenes, VAS dynamically interprets natural-language goals, builds schema-validated editable DAG plans, orchestrates specialist agents, executes real schema-validated tools, enforces deterministic human-in-the-loop approvals, and records tamper-evident verification receipts.

VAS is built completely independently from scratch with zero dependencies on any external assistant project.

## 2. Problem Statement

Modern knowledge and engineering work suffers from five compounding problems:
1. **Fragmented tools**: Planning, research, analytics, code review, workflows, and personal scheduling live in disconnected apps.
2. **Brittle single-prompt chatbots**: Standard LLM wrappers cannot decompose dependencies, recover from tool failures, or verify whether actions actually succeeded.
3. **Disconnected agent sprawl**: Forcing users to manually pick among dozens of narrow chatbots shifts orchestration complexity onto humans.
4. **Opaque execution**: Most AI tools hide which tools ran, what inputs were sent, what observations came back, and why a result should be trusted.
5. **Unsafe autonomy**: Unconstrained writes, auto-merged code, unapproved external messages, and prompt-injected memory create severe operational risks.

See [docs/PROBLEM_STATEMENT.md](docs/PROBLEM_STATEMENT.md) for the complete problem analysis and target personas.

## 3. Proposed Solution

VAS unifies planning, reasoning, specialist collaboration, tool execution, memory, and deterministic safety behind a single runtime (`packages/vas_core`):
- **One Unified Brain (`VASBrain`)** dynamically routes every request across six modes (`direct`, `conversational`, `single_agent`, `multi_agent`, `workflow`, `proactive`).
- **Editable Structured DAG Plans** let users inspect, modify, approve, stop, or rerun dependency graphs before execution.
- **Deterministic Policy & Approval Boundary** classifies every tool call (`low`, `medium`, `high`, `forbidden`), enforces single-use SHA-256 payload-hash-bound approvals on medium/high-risk writes, and records hash-chained evidence receipts.
- **Visible Execution Traces** show real assigned agents, redacted arguments, actual tool observations, retry attempts, and verification outcomes without exposing private model chain-of-thought.

See [docs/SOLUTION_DESCRIPTION.md](docs/SOLUTION_DESCRIPTION.md) for the full technical design.

## 4. Selected Hackathon Themes

| Theme | Scope | Status |
| :--- | :--- | :--- |
| **Theme 1** — Autonomous Task Agents | Included | Implemented & verified |
| **Theme 2** — Tool-Using & API Agents | Included | Implemented & verified |
| **Theme 3** — Multi-Agent Collaboration | Included | Implemented & verified |
| **Theme 4** — Research & Knowledge Agents | Included | Implemented & verified |
| **Theme 5** — Coding & DevOps Agents | Included | Implemented & verified |
| **Theme 6** — Workflow & Business Automation Agents | Included | Implemented & verified |
| **Theme 7** — Personal Assistant Agents | Included | Implemented & verified |
| **Theme 9** — Data & Analytics Agents | Included | Implemented & verified |
| **Theme 10** — Human-in-the-Loop & Safe Agents | Included | Implemented & verified |
| **Theme 11** — Voice & Multimodal Agents | Included | Implemented & verified |
| **Theme 8** — Customer Support & Sales | **Excluded** | Explicitly out of scope |
| **Theme 12** — Agents for Social Good | **Excluded** | Explicitly out of scope |

Full traceability matrix: [docs/HACKATHON_REQUIREMENTS_MATRIX.md](docs/HACKATHON_REQUIREMENTS_MATRIX.md).

## 5. Implemented Features

- **Command Center**: Unified conversational workspace with restrained 3D Three.js intelligence core (`VasIntelligenceCore`), floating composer, inline Markdown rendering, expandable execution trace inspector, and split-view editable DAG planner.
- **Agent Studio**: Live multi-agent Planner → Specialist → Reviewer runner with bounded critique/revision loops, spatial React Flow handoff visualization, and live backend-driven 42-role registry.
- **Integrations Hub**: Dynamic multi-tool function-calling loop (3+ real tools), schema-validated built-in tools, MCP client/server contracts, allowlisted REST adapter, and redacted invocation inspector.
- **Research Lab**: Multi-source synthesis across uploaded documents and reference snapshots, contradiction detection, clickable inline citation Source Inspector, and grounded follow-up Q&A.
- **Developer Studio**: Lazy-loaded Monaco Editor for read-only static PR analysis, line-verified findings, CI failure triage, suggested diffs/tests, and deterministic policy blocking on unapproved repository writes.
- **Automation Studio**: Versioned allowlisted workflow blueprints (Agency Client Onboarding & Invoice PO Cap Validation), idempotency keys, manager RBAC approval queue, and strict no-auto-payment enforcement.
- **Personal Workspace & Memory Manager**: User-isolated long-term memory (with secret and prompt-injection rejection), tasks, timezone-aware durable reminders, and adaptive morning briefings.
- **Analytics Studio**: Read-only CSV ingestion + SQLGlot AST guard + DuckDB execution (`SELECT`-only), statistical anomaly & missing-value scans, and Recharts visualizations.
- **Trust & Approvals Center**: Human-in-the-loop inbox displaying requested operation, responsible agent, target resource, redacted arguments, risk level, expected consequences, and reversibility, paired with a SHA-256 hash-chained evidence ledger.
- **Multimodal Center**: PDF/Markdown/image upload + Web Audio/SpeechRecognition push-to-talk + editable structured intent confirmation before executing tools.
- **Models & Settings**: Live **Oracle — Self-hosted Ollama** management (dynamic `/v1/models` discovery, connection test, latency metrics, CPU-safe concurrency cap, automatic fallback toggle) and accessibility preferences (reduced motion, WebGL toggle).

## 6. Technology Stack

- **Frontend**: React 18, TypeScript (strict), Vite 6, Tailwind CSS 4, React Router, TanStack Query, Zustand, Three.js (custom GLSL shaders), React Flow (`@xyflow/react`), Recharts, Monaco Editor (lazy-loaded), Lucide icons, Vitest + React Testing Library.
- **Backend**: Python 3.11+, FastAPI, Pydantic v2, SQLAlchemy 2.0 (async), Alembic migrations, PostgreSQL 16 + pgvector (and SQLite async for fast local dev/testing), DuckDB + SQLGlot, `httpx`, `bcrypt` / PBKDF2 password hashing, JWT `HttpOnly` cookie + Bearer authentication.
- **Infrastructure**: Dockerfiles (`infra/Dockerfile.api`, `infra/Dockerfile.worker`, `infra/Dockerfile.web`), Docker Compose (`infra/docker-compose.yml`), `apps/web/vercel.json`, `render.yaml`.

## 7. Agent Architecture

```mermaid
flowchart TD
    User["User (Web UI / Voice / Files / API)"] --> API["FastAPI Gateway (/api/v1/* + JWT/Cookie Auth)"]
    API --> Brain["VASBrain (Unified Intent & 6-Mode Router)"]

    Brain --> Ctx["Global Context Engine (User-Scoped Memory, Tasks, Calendar, Docs)"]
    Brain --> Planner["Structured DAG Planner (Schema & Cycle Validator)"]
    Brain --> Orch["Multi-Agent Orchestrator (Planner -> Specialist -> Reviewer)"]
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

## 8. Agent Roles

VAS defines **42 logical specialist roles** across nine functional categories (`packages/vas_core/agents/roster.py`), retrieved dynamically at runtime via `GET /api/v1/agents/roster`. VAS honestly distinguishes **LLM reasoning agents** from **deterministic Python software services**:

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

## 9. Real Tool Integrations

All tools validate inputs and outputs with Pydantic schemas, execute real local DB/AST/file/network operations (never simulated stubs), redact secrets, and record evidence receipts (`packages/vas_core/tools/`):

- `safe_calculator` — Pure AST-allowlisted arithmetic evaluator (zero `eval()`).
- `document_search` — Tenant-scoped full-text search across persisted uploaded artifacts and documents with SHA-256 hashes.
- `task_db_lookup` — Real async SQL query against persisted `PersonalTask` records.
- `calendar_lookup` — Real async SQL query against persisted `CalendarEvent` records.
- `task_mutate` — Medium-risk (`reversible_internal`) task creation/update gated by mandatory human approval.
- `calendar_schedule` — Medium-risk calendar event creation gated by mandatory human approval.
- `http_get_allowlisted` — SSRF-hardened REST adapter allowing only explicit allowlisted HTTPS hosts.
- **MCP Client/Server Adapters** — Least-privilege tool registration and schema validation (`packages/vas_core/tools/mcp.py`).

## 10. AI Integration

VAS routes inference through a server-side **Universal Model Gateway** (`packages/vas_core/models/gateway.py`):
- **Preferred Primary Provider**: **Oracle — Self-hosted Ollama** (`OracleOllamaProvider`, `packages/vas_core/models/providers.py`) connecting over TLS HTTPS to an OpenAI-compatible `/v1` endpoint with server-side Bearer authentication, dynamic `GET /v1/models` model discovery, streaming, structured JSON validation/repair, `reasoning_effort="none"` optimization for thinking-family models (verified live with **`qwen3.6:35b`**), and conservative CPU concurrency limiting (`VAS_ORACLE_MAX_CONCURRENCY=1`).
- **Automatic Resilient Fallback**: Local Ollama (`VAS_OLLAMA_BASE_URL`) and deterministic offline fixture provider (`fake`) for zero-cost offline testing and graceful degradation when remote providers are unavailable.
- **Zero Client-Side Secrets**: API keys exist exclusively in backend environment variables—never in `apps/web/`, Vite `VITE_*` variables, browser storage, or logs.

## 11. Local Installation Instructions

### Prerequisites
- Python `3.11+` (`uv` or `pip`)
- Node.js `20+` and `npm`
- Optional: Docker Desktop for PostgreSQL 16 + pgvector

### Install Dependencies
```powershell
# Backend
uv venv .venv
.\.venv\Scripts\Activate.ps1
uv pip install -e ".[dev]"

# Frontend
cd apps/web
npm install
```

## 12. Environment Variable Setup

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
- `VAS_DATABASE_URL` — Defaults to `sqlite+aiosqlite:///./data/vas_dev.db` for local dev, or `postgresql+asyncpg://...` for PostgreSQL

## 13. Database Setup

### Local SQLite (Zero-Docker Quickstart)
Tables and demo seed data initialize automatically on backend startup, or manually via:
```powershell
.\.venv\Scripts\python.exe -m vas_core.db.seed
```

### PostgreSQL 16 + pgvector (Production / Docker Compose)
```powershell
docker compose -f infra/docker-compose.yml up -d postgres
.\.venv\Scripts\alembic.exe -c infra/alembic.ini upgrade head
.\.venv\Scripts\python.exe -m vas_core.db.seed
```

## 14. Frontend Startup Commands

```powershell
cd apps/web
npm run dev -- --host 127.0.0.1 --port 5173
```
Production build:
```powershell
cd apps/web
npm run build
```

## 15. Backend Startup Commands

```powershell
# Terminal 1 — FastAPI API Server (http://127.0.0.1:8000)
.\.venv\Scripts\uvicorn.exe apps.api.main:app --host 127.0.0.1 --port 8000 --reload

# Terminal 2 — Durable Background Worker
.\.venv\Scripts\python.exe -m apps.worker.main
```

Local demo accounts (tenant `demo-alpha`):
- Admin: `admin@demo.local` / `AdminPass123!`
- Manager: `manager@demo.local` / `ManagerPass123!`
- Member: `member@demo.local` / `MemberPass123!`

## 16. Testing Instructions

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

## 17. Deployment Instructions

VAS is packaged for independent deployment without vendor lock-in:
- **Frontend (Vercel / Netlify)**: Deploy `apps/web` using [apps/web/vercel.json](apps/web/vercel.json) (`npm run build`, output `dist`, set `VITE_API_BASE_URL` to your deployed HTTPS FastAPI backend URL — never put AI keys in `VITE_*`).
- **Backend + Worker + PostgreSQL (Render / Railway / Fly.io)**: Deploy from [render.yaml](render.yaml) or [infra/Dockerfile.api](infra/Dockerfile.api) + [infra/Dockerfile.worker](infra/Dockerfile.worker) with `VAS_DATABASE_URL`, `VAS_JWT_SECRET`, `VAS_CORS_ORIGINS`, `ORACLE_OLLAMA_BASE_URL`, and `ORACLE_OLLAMA_API_KEY` injected as encrypted platform secrets.
- Full deployment guide: [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

## 18. Deployed Application Link

- **Status**: *Pending operator deployment authorization.* Ready-to-deploy production manifests (`apps/web/vercel.json`, `render.yaml`, `infra/Dockerfile.*`) and production builds are verified locally; no public cloud resources were provisioned without explicit user authorization.

## 19. Demo Video Link

- **Status**: *Pending manual recording/upload.* Complete 3–5 minute timed demo script and verification checklist are ready in [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md) and [docs/DEMO_CHECKLIST.md](docs/DEMO_CHECKLIST.md).

## 20. Security Considerations

- **Deterministic Security Boundary**: Authorization, tenant isolation, risk classification, SSRF/private-IP blocking, SQL AST read-only guards, and approval enforcement run in deterministic Python code—never delegated to LLM prompts.
- **Anti-Bypass Approvals**: Medium/high-risk tool calls require persisted single-use approvals bound to exact SHA-256 argument hashes and policy versions; caller-supplied `confirmed=true` shortcuts are rejected.
- **Untrusted Data Isolation**: Uploaded files, web pages, CSV rows, and tool outputs are treated strictly as data; prompt-injection attempts and suspected API keys are blocked from persisting to user memory.
- **Secret Hygiene**: Zero AI API keys appear in `apps/web/src`, `apps/web/dist`, browser `localStorage`/`sessionStorage`, or `.env.example`.

See [docs/SECURITY.md](docs/SECURITY.md) for the full threat model.

## 21. Known Limitations

- **Live PostgreSQL container verification**: Local verification ran on async SQLite because Docker Desktop is currently stopped on this workstation; PostgreSQL 16 + Alembic migrations are configured in `infra/` and ready once Docker or a managed Postgres DB is started.
- **Public Cloud URL & Video Upload**: Deployment to external cloud hosting and public demo video hosting require operator account sign-in/authorization and are intentionally not fabricated.
- **Local Voice / OCR Weights**: Browser Web Speech API works out of the box with editable text fallback; optional local Whisper/Tesseract OCR binaries are not bundled in the default Python virtualenv.

See [docs/KNOWN_LIMITATIONS.md](docs/KNOWN_LIMITATIONS.md) and [docs/HACKATHON_READINESS_REPORT.md](docs/HACKATHON_READINESS_REPORT.md).
