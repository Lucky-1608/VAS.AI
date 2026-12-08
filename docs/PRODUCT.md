# VAS OS — Product Charter (`docs/PRODUCT.md`)

## Vision
VAS OS is an auditable, multimodal, multi-agent operating system where users express plain-language goals, inspect and edit structured plans, watch distinct reasoning roles collaborate using real schema-validated tools, and enforce deterministic human-in-the-loop safety gates before any risky side effect executes.

## Scope (Hackathon Themes 1–11)
Theme 12 is explicitly **out of scope**.

| Theme | Domain Module | Narrow Demo Use Case |
|---|---|---|
| 1. Autonomous Task Agents | Command Center & Durable DAG Runtime | Student hackathon preparation goal using local uploaded requirements, persisted tasks, and deterministic calculator/calendar lookup |
| 2. Tool-Using & API Agents | Tool Registry, MCP & REST Adapters | Plain-language goal dynamically invoking ≥3 real local tools (document search, task DB lookup, safe calculator, approval-gated task create) |
| 3. Multi-Agent Collaboration | Agent Studio & Typed Orchestrator | Planner, Specialist, Reviewer (+ Researcher) collaborating with critique/revision loop and bounded turns |
| 4. Research & Knowledge Agents | Research Lab | Cited technical research combining public/curated documentation and uploaded specs with contradiction detection |
| 5. Coding & DevOps Agents | Developer Studio | Read-only PR review and CI failure triage with commit/file/line evidence and approval-gated patch proposals (no auto-run/merge) |
| 6. Workflow & Business Automation | Automation Studio | Web/AI agency client enquiry and onboarding workflow with signed webhook/form trigger, structured extraction, manager approval, and escalation |
| 7. Personal Assistants | Personal Workspace | Student/developer memory, goals, milestones, progress-adaptive daily plan, morning briefing, and timezone-aware reminders |
| 8. Customer Support & Sales | Customer Operations | Synthetic small online retail store: order lookup, policy Q&A, ticket lifecycle, consented leads, and human handoff |
| 9. Data & Analytics Agents | Analytics Studio | Read-only agency sales/ops CSV analytics with DuckDB/Polars/SQLGlot guard, visible SQL, validated charts, and ambiguity clarification |
| 10. Human-in-the-Loop & Safe Agents | Trust Center & Policy Gateway | Risk classification, single-use payload-bound approvals, evidence receipts, stop control, and prompt-injection defenses |
| 11. Voice & Multimodal Agents | Multimodal Center | Hackathon announcement PDF/image upload + editable StructuredIntent + browser push-to-talk/TTS with text fallback |

## Assumptions, Prerequisites & Eligibility Notes
- **Organizer Eligibility**: The referenced hackathon theme document does not specify whether multi-theme submissions or prior-project extensions are allowed. This codebase is built completely from scratch. **Theme 3 (Multi-Agent Collaboration)** is recommended as the primary submission track, with the remaining 10 themes presented as integrated platform capabilities unless organizers permit multi-theme entries.
- **Zero Paid Services by Default**: All core flows run locally using deterministic local tools, synthetic datasets, local Ollama / configurable OpenAI-compatible models, or explicit test fixtures (`fake` deterministic provider for CI/offline demos). Cloud LLM APIs, Google Calendar, GitHub live tokens, external email/CRM, and paid hosting are opt-in only.
- **Environment Observed**: Windows host with Python 3.11.15, `uv`, Node.js v24.16.0, npm 11.16.0, Docker 29.9.3 / Compose v5.7.1. Local PostgreSQL daemon is not pre-installed outside Docker, and Docker Desktop daemon must be started to run live PostgreSQL container integration tests.
- **Public Demo Boundary**: Public demos must run in an isolated demo environment with synthetic seed records, read-only repo tools, bounded provider quotas, and no local-device or real external account access.
