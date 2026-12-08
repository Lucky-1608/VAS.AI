# VAS OS — System Architecture (`docs/ARCHITECTURE.md`)

## Architectural Style
VAS OS is implemented as a **modular monolith + separate durable worker** in a single monorepo. All eleven domain themes share one typed runtime (`packages/vas_core`) rather than eleven disconnected chatbots or microservices.

```mermaid
flowchart TB
    Web["apps/web (React + TypeScript + Vite + Tailwind)"]
    API["apps/api (FastAPI /api/v1 + SSE)"]
    Worker["apps/worker (Durable Step & Schedule Worker)"]
    Core["packages/vas_core"]
    DB["PostgreSQL (+ optional pgvector)"]
    Models["Model Gateway (Ollama / OpenAI-compat / Cloud / Fake)"]
    Tools["Tool Registry (Local Tools / MCP / Allowlisted REST)"]

    Web -->|HTTPS REST + SSE| API
    API --> Core
    Worker --> Core
    Core --> DB
    Core --> Models
    Core --> Tools
```

## Core Subsystems (`packages/vas_core`)
1. **Configuration & Observability (`config.py`, `logging.py`, `errors.py`)**: Pydantic settings, UTC timestamp helpers, correlation IDs, secret redaction filter, and centralized JSON error envelope (`{error: {code, message, details, correlation_id}}`).
2. **Database & Identity (`db/`, `auth/`)**: Async SQLAlchemy 2.0 + Alembic migrations for PostgreSQL. Tenant-scoped repository helpers, UUID primary keys, Argon2id/PBKDF2-fallback password hashing (Argon2id via `argon2-cffi` / `passlib` or `argon2`), short-lived JWT access tokens, rotating refresh tokens with revocation, RBAC (`member`, `manager`, `admin`) + resource permissions.
3. **Model Gateway (`models/`)**: Async `ModelProvider` protocol supporting chat, streaming, structured JSON output with bounded repair, native/structured tool calling, embeddings with dimension/model metadata, configurable routing policies (local-first privacy, cost/latency ceilings), 40 RPM token-bucket rate limiter, circuit breaker, exponential backoff with jitter, `Retry-After` handling, and redacted usage telemetry.
4. **Policy Engine, Approvals & Verification (`security/`)**: Deterministic authorization and risk classifier (`low`, `medium`, `high`, `forbidden`), SSRF-safe URL validator, prompt-injection delimiter & defense layer, durable single-use approval records bound to canonical SHA-256 payload hash, tamper-evident hash-chained evidence receipts, and explicit outcome states (`verified`, `failed`, `unverified`, `blocked`, `canceled`, `uncertain`).
5. **Tool Registry & MCP/REST (`tools/`)**: Typed `ToolSpec` registry filtered by actor permissions & model capabilities, Pydantic input/output validation, dry-run previews, four built-in local tools (`document_search`, `task_db_lookup`, `safe_calculator`, `task_mutate`), MCP client/server contracts, and allowlisted REST adapter registry.
6. **Autonomous Planner & Durable Runtime (`runtime/`)**: `Goal`, `PlanVersion`, `Step`, `Dependency`, `Run`, `StepAttempt`, `Artifact`, `EvidenceReceipt`. DAG validation (cycle & missing dependency rejection), editable versioned plans that invalidate stale approvals, transactional lease-based worker claiming, bounded retry & replanning, cooperative cancellation, rerun with fresh policy checks, and cursor-based SSE event replay.
7. **Multi-Agent Orchestrator (`agents/`)**: Distinct `AgentSpec` roles (`planner`, `specialist`, `reviewer`, `researcher`), explicit typed `HandoffEnvelope`, scoped artifact sharing, bounded critique/revision turns, and deterministic escalation.
8. **Domain Modules (`domains/`)**:
   - `personal`: User-scoped memory with provenance/consent/deletion, goals, milestones, tasks, progress-adaptive planner, morning briefing, and durable timezone-aware scheduler.
   - `research`: Sub-question decomposition, curated public + safe URL + uploaded document ingestion, chunking/hybrid retrieval, claim-to-citation verifier, contradiction detector, and Markdown/HTML export.
   - `developer`: Scoped read-only repository/diff/CI log ingestion, static analysis & symbol indexing, file/line-verified findings, test suggestions, and approval-bound patch artifacts (never auto-run/merge).
   - `automation`: Versioned `WorkflowDefinition` / `WorkflowRun`, signed idempotent webhooks/forms, agency client onboarding, manager approval queue, and escalation.
   - `support`: Isolated synthetic retail store (customers, orders, products, policies, tickets, leads), customer identity isolation, policy-grounded answers, and human handoff.
   - `analytics`: Isolated CSV dataset upload & profiling, DuckDB + Polars + SQLGlot single-SELECT read-only execution with timeouts/row caps, validated Recharts specs, and formula-injection-safe CSV export.
   - `multimodal`: Document/PDF/image extraction with MIME/size checks, editable `StructuredIntent`, optional local STT/TTS hooks, and reliable text fallback.

## Versioned API & Event Contracts
- **Base Prefix**: `/api/v1`
- **Public Minimal Health**: `GET /health` (returns `{status: "ok"}` only; zero internal metadata)
- **Readiness**: `GET /ready` (authenticated or minimal DB status)
- **Auth**: `/api/v1/auth/{login,refresh,logout,me}`
- **Models**: `/api/v1/models/{providers,health,routes,usage}`
- **Safety/Trust**: `/api/v1/approvals/*`, `/api/v1/audit/*`, `/api/v1/evidence/*`
- **Tools**: `/api/v1/tools/*`, `/api/v1/mcp/*`
- **Goals & Runs**: `/api/v1/goals/*`, `/api/v1/runs/*`, `GET /api/v1/runs/{run_id}/events?cursor=<seq>` (SSE)
- **Agents**: `/api/v1/agents/*`
- **Domains**: `/api/v1/personal/*`, `/api/v1/research/*`, `/api/v1/developer/*`, `/api/v1/automation/*`, `/api/v1/support/*`, `/api/v1/analytics/*`, `/api/v1/multimodal/*`

### Canonical Event Schema (`RunEvent`)
```json
{
  "event_id": "uuid",
  "seq": 42,
  "tenant_id": "uuid",
  "run_id": "uuid",
  "step_id": "step_1",
  "event_type": "step.completed",
  "actor_role": "specialist",
  "timestamp_utc": "2026-12-08T05:00:00Z",
  "payload": {},
  "prev_hash": "sha256...",
  "event_hash": "sha256..."
}
```

## Phase Dependency Graph (00 → 15)
```mermaid
flowchart LR
    P00["00 Charter"] --> P01["01 Foundation & Auth"]
    P01 --> P02["02 Model Gateway"]
    P01 --> P03["03 Policy & Approvals"]
    P02 --> P04["04 Tools & MCP"]
    P03 --> P04
    P04 --> P05["05 Autonomous DAG"]
    P05 --> P06["06 Multi-Agent"]
    P06 --> P07["07 Personal"]
    P06 --> P08["08 Research"]
    P06 --> P09["09 Developer"]
    P06 --> P10["10 Automation"]
    P06 --> P11["11 Support/Sales"]
    P06 --> P12["12 Analytics"]
    P06 --> P13["13 Multimodal"]
    P07 --> P14["14 Integrated Web UI"]
    P08 --> P14
    P09 --> P14
    P10 --> P14
    P11 --> P14
    P12 --> P14
    P13 --> P14
    P14 --> P15["15 Validation & Submission"]
```
