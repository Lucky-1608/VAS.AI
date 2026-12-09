# VAS — Autonomous Multi-Agent Intelligence Platform

> **One intelligence. Many capabilities.**  
> An independent, multimodal autonomous multi-agent platform built for the **AI Agents Hackathon — Theme 3: Multi-Agent Collaboration**, deployed live on **Vercel + Azure Container Apps + Supabase PostgreSQL + Oracle Cloud Ollama (`qwen3.6:35b`)**.

- **Live Deployed App**: [https://web-one-swart-96.vercel.app](https://web-one-swart-96.vercel.app) *(public landing page + one-click **Try Demo** isolated guest sandbox or account registration)*
- **Live Backend API**: [https://vas-api.jollyhill-9acc6d75.centralindia.azurecontainerapps.io/health](https://vas-api.jollyhill-9acc6d75.centralindia.azurecontainerapps.io/health) · [Interactive OpenAPI Docs](https://vas-api.jollyhill-9acc6d75.centralindia.azurecontainerapps.io/api/v1/docs)
- **Primary Hackathon Theme**: **Theme 3 — Multi-Agent Collaboration** *(with integrated planning, real tool calling, cited research, read-only code & SQL analytics, business automation sub-agent, multimodal input, and human-in-the-loop safety; Theme 8 and Theme 12 are explicitly excluded)*

---

## Table of Contents
1. [Problem Statement](#1-problem-statement)
2. [Solution Description](#2-solution-description)
3. [Theme 3: Multi-Agent Collaboration (Deep Dive)](#3-theme-3-multi-agent-collaboration-deep-dive)
4. [Agent Architecture & Hand-off Diagram](#4-agent-architecture--hand-off-diagram)
5. [Mandatory Agent Capabilities Checklist](#5-mandatory-agent-capabilities-checklist)
6. [Real Tool Integrations](#6-real-tool-integrations)
7. [Tech Stack & Live Cloud Architecture](#7-tech-stack--live-cloud-architecture)
8. [Authentication, Guest Demo Sandbox & Security](#8-authentication-guest-demo-sandbox--security)
9. [Project Setup & Local Execution](#9-project-setup--local-execution)
10. [Testing & Verification](#10-testing--verification)
11. [Deployment](#11-deployment)
12. [Known Limitations](#12-known-limitations)

---

## 1. Problem Statement

Complex knowledge, engineering, and operations work rarely succeeds inside a single prompt or a single app. Individuals and teams face five recurring pain points:

1. **Single-Prompt Blind Spots**: Asking one monolithic prompt to plan, query data, draft an answer, and grade its own work causes role confusion, skipped requirements, and hallucinations.
2. **Fragmented Tools & Manual "Glue Work"**: Completing one goal—reading requirements, inspecting tasks, calculating budgets, auditing code, querying revenue CSVs, or validating a vendor invoice—requires manually switching across disconnected apps.
3. **Disconnected Single-Purpose Bots**: Many AI tools expose dozens of separate bots, forcing users to guess which assistant to open and repeat context across silos.
4. **Opaque Execution & Weak Error Recovery**: Standard chat wrappers show loading spinners instead of a transparent trace of the agent's plan, tool calls, observations, retries, and verification status.
5. **Unsafe Autonomy & Weak Isolation**: Prompt-only guardrails cannot safely govern database writes, repository edits, or financial workflows, and shared demo logins expose user data across sessions.

Full analysis: [docs/PROBLEM_STATEMENT.md](docs/PROBLEM_STATEMENT.md).

---

## 2. Solution Description

**VAS** gives users **one unified workspace** powered by a structured **Multi-Agent Collaboration** runtime (`packages/vas_core`) and a deterministic Python safety boundary:

- **One Unified Entry Point (`VASBrain`)**: Users describe a goal once in plain language. `VASBrain` (`packages/vas_core/brain/central.py`) dynamically selects the right execution mode (`direct`, `conversational`, `single_agent`, `multi_agent`, `workflow`, or `proactive`) without forcing users to switch bots.
- **Structured Multi-Agent Collaboration**: `MultiAgentOrchestrator` (`packages/vas_core/agents/orchestrator.py`) coordinates distinct **Planner**, **Specialist / Worker** (including the **Business Automation Sub-Agent**), and **Reviewer** agents with typed persisted handoffs, a critique/revision loop, and a strict `max_turns` bound.
- **Editable Versioned Plans & Durable Execution**: `PlannerService` produces schema-validated, cycle-checked DAG plans that users can inspect, edit, version, execute, stop/cancel, or rerun via `RunExecutor` and the durable background worker (`apps/worker`).
- **Real Schema-Validated Tools**: Agents invoke real database queries, full-text document search, AST-safe arithmetic, read-only SQL analytics, SSRF-hardened REST calls, and MCP adapters—every call validated with Pydantic and displayed in the UI trace.
- **Deterministic Human-in-the-Loop Governance**: Medium- and high-risk writes pause execution for single-use, SHA-256 payload-bound human approval in **Trust & Approvals**, with every execution recorded in a hash-chained evidence ledger.

Full technical specification: [docs/SOLUTION_DESCRIPTION.md](docs/SOLUTION_DESCRIPTION.md).

---

## 3. Theme 3: Multi-Agent Collaboration (Deep Dive)

### Why Splitting Work Across Specialist Agents Improves Quality
A single prompt trying to plan, fetch evidence, write a deliverable, and critique itself suffers from context dilution and self-grading bias. Splitting responsibilities across separate specialist agents with dedicated instructions, tool scopes, and persisted artifacts provides:
- **Focused Reasoning**: Each agent sees only the instructions and context required for its stage (decomposition vs. tool execution vs. adversarial audit).
- **Independent Critique & Verification**: The **Reviewer** audits the **Specialist's** draft against the **Planner's** original acceptance criteria and actual tool observations rather than grading its own output.
- **Least-Privilege Tooling**: Deterministic policy checks restrict which tools each role may call (for example, preventing a Reviewer from mutating workspace state).

### Core Collaborating Agents
| Agent Role | Registry ID | Responsibility | Persisted Output |
| :--- | :--- | :--- | :--- |
| **Planner Agent** | `planner` | Decomposes natural-language goals into verifiable acceptance criteria, step dependencies, and authorized tool selections. | `planner_brief` + acceptance criteria & versioned DAG plan |
| **Specialist Worker** | `specialist` | Executes real tools (`document_search`, `task_db_lookup`, `safe_calculator`, domain tools) to produce an evidence-backed deliverable. | Grounded draft artifact + redacted tool call traces |
| **Business Automation Sub-Agent** | `business_automation` | Runs inside the core orchestrator for structured workflows (client onboarding intake, invoice PO-cap validation with `auto_paid=false`). | Structured JSON workflow output + escalation flags |
| **Skeptical Reviewer Agent** | `reviewer` | Verifies specialist drafts against acceptance criteria and observed tool outputs, returning `accept` or `revise` with concrete defect notes. | Review verdict (`accept` / `revise`) + critique rationale |

*(VAS also distinguishes **LLM reasoning agents** from **deterministic Python services** such as `policy_enforcement`, `approval_management`, `sql_agent` AST guard, and `audit_compliance` across its dynamic registry in [packages/vas_core/agents/roster.py](packages/vas_core/agents/roster.py).)*

### Orchestrator, Hand-offs, Critique Loop & Turn Limit
Implemented in `MultiAgentOrchestrator` ([packages/vas_core/agents/orchestrator.py](packages/vas_core/agents/orchestrator.py)):
1. **Typed Hand-off Mechanism**: Every transition (`Planner → Specialist / Business Automation → Reviewer → [Revision]`) is persisted to `agent_runs` and `handoff_records` with source role, target role, turn number, and artifact payload.
2. **Review & Critique Loop**: When the Reviewer spots an omission, missing calculation, or unsupported claim, it issues a structured `revise` handoff back to the Specialist for targeted correction, followed by a fresh review pass.
3. **Hard Turn Limit (`max_turns`)**: `execute_collaborative_goal(..., max_turns=6)` strictly bounds total agent turns. If consensus is not reached within `max_turns`, orchestration halts safely, marks the run escalated, and surfaces the exact state to the user—preventing infinite loops.
4. **Per-Agent UI Attribution**: **Agent Studio** (`/app/agents`) renders an interactive React Flow (`@xyflow/react`) handoff graph and per-agent timeline clearly displaying **which agent produced which output**, which tools ran, and how many review turns occurred.

---

## 4. Agent Architecture & Hand-off Diagram

```mermaid
flowchart TD
    User["User (Public Landing / Login / Try Demo Guest Sandbox)"] --> API["FastAPI Gateway (/api/v1/* + HttpOnly JWT Auth)"]
    API --> Brain["VASBrain Coordinator (Intent & 6-Mode Router)"]

    Brain --> Ctx["Tenant-Scoped Context Engine (Conversations, Tasks, Docs, Memory)"]
    Brain --> Planner["Planner Agent (Acceptance Criteria & Editable DAG Plans)"]
    Brain --> Orch["Multi-Agent Orchestrator (max_turns Bounded)"]

    subgraph Theme3["Theme 3: Multi-Agent Collaboration Layer"]
        P["Planner Agent"] -->|"Typed Handoff"| S["Specialist Workers & Business Automation Sub-Agent"]
        S -->|"Draft + Tool Evidence"| R["Skeptical Reviewer Agent"]
        R -->|"revise (within max_turns)"| S
        R -->|"accept"| Done["Verified Synthesis"]
    end

    Orch --> Theme3
    Planner --> Runtime["Durable DAG Runtime & Background Worker (Retries, Replan, Cancel, SSE)"]
    Theme3 --> Gateway["Universal Model Gateway (Oracle Ollama qwen3.6:35b -> Local/Fallback)"]
    Planner --> Gateway

    subgraph Safety["Deterministic Python Safety & Tool Boundary"]
        Policy["Policy Engine (Low / Medium / High / Forbidden + SSRF + SQL AST Guard)"]
        Approval["Human Approval Service (Single-Use, SHA-256 Payload-Bound)"]
        Tools["Real Tool Executor (DB Lookup, Doc Search, Calculator, Task Mutate, MCP, REST)"]
        Evidence["Hash-Chained Evidence Ledger & Audit Log"]
    end

    Runtime --> Policy
    S --> Policy
    Policy -->|"Medium / High Risk"| Approval
    Approval -->|"Approved Once"| Tools
    Policy -->|"Low Risk"| Tools
    Tools --> Evidence
    Evidence --> User
```

---

## 5. Mandatory Agent Capabilities Checklist

| Mandatory Capability | How VAS Implements It |
| :--- | :--- |
| **Goal → Plan → Step-by-Step Execution → Result** | Natural-language goals in Command Center (`/app`) produce editable, versioned DAG plans executed step by step via `RunExecutor` and `apps/worker`, returning a verified summary and persisted run history. |
| **At Least Two Real Tools** | **7+ real schema-validated tools** (`document_search`, `task_db_lookup`, `calendar_lookup`, `safe_calculator`, `task_mutate`, `calendar_schedule`, `http_get_allowlisted`) plus DuckDB/SQLGlot read-only SQL analytics and MCP adapters. |
| **Visible Step-by-Step Trace in UI** | Live execution traces in Command Center & Agent Studio show the plan, active specialist agents, handoffs, redacted tool arguments, actual tool observations, latency in milliseconds, and verification status. |
| **Error & Uncertainty Handling** | Bounded step retries, controlled replanning on transient failures, `ModelGateway` circuit breakers and automatic provider fallback, explicit `clarifications_needed` prompts for ambiguous queries, and honest `verified` / `unverified` / `blocked` / `canceled` statuses. |
| **Human Approval for Risky Actions** | Deterministic `PolicyEngine` pauses medium/high-risk mutations (e.g., `task_mutate`, `calendar_schedule`, over-limit invoices) and requires single-use, SHA-256 payload-bound approval in **Trust & Approvals** (`/app/trust`)—plus live **Stop** cancellation and rejection blocking. |

---

## 6. Real Tool Integrations

All tools enforce strict Pydantic input/output schemas in [packages/vas_core/tools/](packages/vas_core/tools/):
- `document_search`: Tenant-scoped search over persisted workspace documents with clickable citation provenance.
- `task_db_lookup` & `calendar_lookup`: Real async PostgreSQL/SQLite queries over persisted tasks and schedules.
- `safe_calculator`: Pure AST-allowlisted arithmetic evaluator (never uses `eval()`).
- `task_mutate` & `calendar_schedule`: Reversible internal write tools strictly gated behind single-use human approvals.
- `http_get_allowlisted`: SSRF-hardened REST client blocking localhost, private subnets, link-local, and cloud metadata IPs.
- **Read-Only SQL & Analytics (`packages/vas_core/domains/analytics.py`)**: `SQLGlot` AST enforcement allowing `SELECT`-only queries over uploaded CSV datasets via DuckDB with anomaly detection and Recharts visualizations.
- **MCP Client/Server Registry (`packages/vas_core/tools/mcp.py`)**: Least-privilege tool discovery and schema validation.

---

## 7. Tech Stack & Live Cloud Architecture

| Layer | Implementation |
| :--- | :--- |
| **Frontend** | React 18, TypeScript (strict), Vite 6, React Router, Tailwind CSS 4, TanStack Query, Zustand, React Flow (`@xyflow/react`), Recharts, Monaco Editor, Three.js (lazy-loaded 3D intelligence core) |
| **Backend** | Python 3.11+, FastAPI, Uvicorn, Pydantic v2, Argon2id password hashing, `HttpOnly; SameSite=Lax` JWT cookies + rotating refresh tokens |
| **Database** | **Supabase PostgreSQL** (`ap-south-1` Transaction Pooler via SQLAlchemy 2.0 `asyncpg` + Alembic migrations) in production; async SQLite (`aiosqlite`) for zero-Docker local dev |
| **AI Model Layer** | Backend-only **Universal Model Gateway** connected to self-hosted **Oracle Cloud Ollama (`qwen3.6:35b`)** over HTTPS with `/v1/models` discovery, streaming, JSON repair, concurrency limits, and automatic fallback. **Zero AI keys exist in frontend code or `VITE_*` variables.** |
| **Cloud Hosting** | Frontend on **Vercel** ([apps/web/vercel.json](apps/web/vercel.json) with same-origin `/api/*` proxy); Backend on **Azure Container Apps** ([infra/Dockerfile.api](infra/Dockerfile.api), published to `ghcr.io/lucky-1608/vas-api:latest`) |

---

## 8. Authentication, Guest Demo Sandbox & Security

- **Public Landing & Auth Flow**: `/` serves the public landing page (code-split cleanly at ~26 kB, ~6.7 kB gzip). `/register` and `/login` provision isolated per-user tenants with Argon2id password hashes and `HttpOnly` JWT cookies. Unauthenticated visits to `/app/*` redirect safely to `/login?next=...` with open-redirect validation (`getSafeRedirectPath`).
- **Restricted Hackathon Guest Sandbox (`Try Demo`)**: Clicking **Try Demo** calls `POST /api/v1/auth/demo-session`, creating an **isolated temporary guest tenant** (`role="guest"`, `is_guest=True`, 2-hour expiry, 60-request execution budget, automatic cleanup)—never shared admin credentials. Guests can run goals, tools, multi-agent collaboration, and reversible approval workflows while being deterministically blocked (`403`) from private personal memories, model provider diagnostics/config, and other users' data.
- **Prompt Injection & Unsafe Tool Protections**:
  - Retrieved documents, web pages, CSV cells, and tool outputs are strictly separated from system instructions.
  - Suspected prompt-injection payloads and credential patterns are rejected from personal memory writes (`403`).
  - Tool risk levels, SSRF blocks, SQL read-only AST checks, and single-use SHA-256 approval verification run in deterministic Python code—never delegated to the LLM.
  - Developer Studio runs read-only code review and explicitly blocks unattended patch/merge writes (`403`).

Full threat model: [docs/SECURITY.md](docs/SECURITY.md).

---

## 9. Project Setup & Local Execution

**Prerequisites**: Python `3.11+` and Node.js `20+` (or `22`).

### 1. Clone & Install Dependencies
```powershell
git clone https://github.com/Lucky-1608/VAS.AI.git
cd VAS.AI

python -m venv .venv
.\.venv\Scripts\Activate.ps1   # macOS/Linux: source .venv/bin/activate
python -m pip install -e ".[dev]"
npm --prefix apps/web ci
```

### 2. Configure Environment (`.env`)
Copy [.env.example](.env.example) to `.env`. For quick offline local testing without external credentials:
```dotenv
VAS_ENV=development
VAS_DATABASE_URL=sqlite+aiosqlite:///./data/vas_dev.db
VAS_PRIMARY_PROVIDER=fake
VAS_DEFAULT_MODEL_PROVIDER=fake
VAS_PUBLIC_DEMO_MODE=true
VAS_ALLOW_SEED_USERS=true
```
For live inference with Oracle Cloud Ollama and Supabase PostgreSQL, set `ORACLE_OLLAMA_BASE_URL`, `ORACLE_OLLAMA_API_KEY`, `ORACLE_OLLAMA_MODEL=qwen3.6:35b`, `VAS_PRIMARY_PROVIDER=oracle_ollama`, and your Supabase Pooler `VAS_DATABASE_URL` strictly in backend `.env`.

### 3. Apply Database Migrations
```powershell
python -c "from pathlib import Path; Path('data').mkdir(exist_ok=True)"
python -m alembic -c infra/alembic.ini upgrade head
```

### 4. Start API, Background Worker & Frontend
Run each command in a separate terminal from the repository root:

| Process | Command | URL |
| :--- | :--- | :--- |
| **FastAPI Backend** | `python -m uvicorn apps.api.main:app --host 127.0.0.1 --port 8000` | `http://127.0.0.1:8000/api/v1/docs` |
| **Durable Worker** | `python -m apps.worker.main` | Background DAG executor |
| **React Frontend** | `npm --prefix apps/web run dev -- --host 127.0.0.1 --port 5173` | `http://127.0.0.1:5173` |

Open `http://127.0.0.1:5173`, click **Try Demo** (or **Get Started** to create an account), and explore **Command Center** (`/app`), **Agent Studio** (`/app/agents`), **Trust & Approvals** (`/app/trust`), **Research** (`/app/research`), **Developer** (`/app/developer`), and **Analytics** (`/app/analytics`).

---

## 10. Testing & Verification

```powershell
# Backend lint + full test suite (auth, guest isolation, multi-agent, tools, domains, security)
python -m ruff check packages apps tests evaluations
python -m pytest -v

# Frontend unit tests + strict TypeScript check + production build
npm --prefix apps/web test
npm --prefix apps/web run build
```

- **GitHub Actions CI**: [.github/workflows/ci.yml](.github/workflows/ci.yml) runs backend tests against PostgreSQL, frontend tests/build, and end-to-end Chromium browser checks against production containers.
- **Postman v2.1 Collection**: [docs/api/VAS_Hackathon_Collection.postman_collection.json](docs/api/VAS_Hackathon_Collection.postman_collection.json) & [VAS_Local.postman_environment.json](docs/api/VAS_Local.postman_environment.json).

---

## 11. Deployment

- **Azure Container Apps + Vercel + Supabase Guide**: [docs/DEPLOYMENT_AZURE_VERCEL.md](docs/DEPLOYMENT_AZURE_VERCEL.md)
- **Automated GHCR Image Workflow**: [.github/workflows/publish-api-image.yml](.github/workflows/publish-api-image.yml)
- **One-Command Deploy Script**: [infra/deploy-all.ps1](infra/deploy-all.ps1) & [infra/azure/deploy-container-app.ps1](infra/azure/deploy-container-app.ps1)
- **General Docker / Render Guide**: [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) · [render.yaml](render.yaml)

---

## 12. Known Limitations

- Auth rate-limiting and guest request budget counters currently run in-process memory; multi-replica deployments should back them with Redis or PostgreSQL.
- Password reset and email verification flows are intentionally omitted to keep registration lightweight for hackathon evaluation.
- Browser Web Speech API works out of the box with editable text fallback; optional local Whisper/Tesseract binaries are not bundled in the default image.
- Full verification log & status matrix: [docs/IMPLEMENTATION_STATUS.md](docs/IMPLEMENTATION_STATUS.md) · [docs/KNOWN_LIMITATIONS.md](docs/KNOWN_LIMITATIONS.md).
