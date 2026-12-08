# VAS OS Versioned API Reference (`docs/API_REFERENCE.md`)

All protected endpoints require `Authorization: Bearer <access_token>` and enforce tenant isolation, RBAC, and `PolicyEngine` checks. OpenAPI schema is served at `GET /api/v1/openapi.json` and Swagger UI at `GET /api/v1/docs`.

| Group | Method & Path | Purpose |
|---|---|---|
| **Health** | `GET /health`, `GET /ready` | Minimal public liveness & DB readiness |
| **Auth** | `POST /api/v1/auth/{login,refresh,logout}`, `GET /api/v1/auth/me` | Argon2id login, rotating refresh tokens, logout, actor profile |
| **VAS Brain** | `POST /api/v1/brain/interact` | Unified single-assistant entry point selecting 1 of 6 execution modes dynamically |
| **Conversations** | `GET /api/v1/brain/conversations`, `GET /api/v1/brain/conversations/{id}` | User-scoped persisted conversation history |
| **Event Bus** | `GET /api/v1/events` | Tenant-scoped persisted lifecycle events |
| **Goals & Runs** | `POST/GET /api/v1/goals`, `PUT /api/v1/goals/{id}/plan`, `POST /api/v1/goals/{id}/start`, `GET /api/v1/runs`, `GET /api/v1/runs/{id}`, `POST /api/v1/runs/{id}/{cancel,rerun}`, `GET /api/v1/runs/{id}/events?cursor=` | Editable versioned DAGs, durable runs, stop/rerun, SSE cursor replay |
| **Agents (42)** | `GET /api/v1/agents/roster`, `POST /api/v1/agents/{collaborate,compare-baseline}` | 42-role registry discovery, Planner/Specialist/Reviewer collaboration & rubric comparison |
| **Tools & MCP** | `GET /api/v1/tools`, `POST /api/v1/tools/{execute,loop}`, `GET /api/v1/tools/invocations` | Tool catalog, policy-gated direct execution, dynamic function-calling loop, redacted logs |
| **Trust & Safety** | `GET /api/v1/approvals`, `POST /api/v1/approvals/{id}/decide`, `GET /api/v1/evidence` | Single-use payload-hash approvals & tamper-evident evidence ledger |
| **Models** | `GET /api/v1/models/diagnostics` | Provider health, 40 RPM quota telemetry, privacy mode, redacted usage |
| **Personal** | `GET/POST /api/v1/personal/memories`, `PUT/DELETE /api/v1/personal/memories/{id}`, `PUT /api/v1/personal/preferences`, `GET/POST /api/v1/personal/tasks`, `PATCH /api/v1/personal/tasks/{id}`, `GET /api/v1/personal/briefing`, `GET/POST /api/v1/personal/reminders`, `GET /api/v1/personal/calendar` | Scoped memory, tasks, calendar, morning briefing, reminders |
| **Research** | `GET/POST /api/v1/research/sessions`, `POST /api/v1/research/sessions/{id}/followup`, `GET /api/v1/research/sessions/{id}/export` | Cited research, contradictions, knowledge graph, follow-ups, MD/HTML export |
| **Developer** | `GET/POST /api/v1/developer/reviews`, `POST /api/v1/developer/reviews/{id}/patch` | Read-only PR & CI review, line-verified findings, approval/stale-base patch gate |
| **Automation** | `GET /api/v1/automation/dashboard`, `POST /api/v1/automation/enquiries`, `POST /api/v1/automation/webhooks/onboarding`, `POST /api/v1/automation/runs/{id}/decide`, `POST /api/v1/automation/invoices` | Onboarding workflows, signed HMAC webhooks, invoice PO validation, manager approvals |
| **Analytics** | `GET /api/v1/analytics/datasets`, `POST /api/v1/analytics/datasets/upload`, `POST /api/v1/analytics/query`, `GET /api/v1/analytics/runs/{id}/export.csv`, `GET /api/v1/analytics/datasets/{id}/anomalies` | CSV upload/profiling, read-only SQLGlot/DuckDB queries, charts, anomaly scan, safe CSV export |
| **Multimodal** | `GET /api/v1/multimodal/artifacts`, `POST /api/v1/multimodal/upload`, `POST /api/v1/multimodal/artifacts/{id}/confirm`, `DELETE /api/v1/multimodal/artifacts/{id}` | PDF/PNG/JPEG/Markdown ingestion, editable StructuredIntent confirmation, artifact deletion |
