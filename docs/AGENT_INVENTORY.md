# VAS Agent Inventory (`docs/AGENT_INVENTORY.md`)

VAS defines **42 logical roles across 9 functional categories (A–I)** in [roster.py](../packages/vas_core/agents/roster.py), managed by `AgentRegistry` and activated on demand by `VASBrain` and `MultiAgentOrchestrator`.

> **Architectural Honesty**: VAS does **not** run 42 continuous LLM loops or wrap deterministic database/policy logic in fake LLM prompts. Every role explicitly declares `execution_kind`:
> - **`reasoning_agent` (29 roles)**: On-demand reasoning roles executing through `ModelGateway` and `ToolExecutor` within strict tool allowlists, turn caps, and token budgets.
> - **`deterministic_service` (13 roles)**: Deterministic Python services (`PolicyEngine`, `ApprovalService`, `EventBus`, `SQLGlot/DuckDB`, `Polars`, `Scheduler`, `AgentRegistry`) handling security, validation, math, stats, scheduling, and audit trails.

| # | Category | Role | Display Name | Execution Kind | Core Capabilities |
|---|---|---|---|---|---|
| 1 | A — Core | `master_orchestrator` | VAS Master Orchestrator | `deterministic_service` | orchestration, handoff_routing, dag_execution |
| 2 | A — Core | `planner` | VAS Planning Agent | `reasoning_agent` | planning, goal_decomposition, dag_design |
| 3 | A — Core | `specialist` | VAS Execution Agent | `reasoning_agent` | execution, tool_use, synthesis |
| 4 | A — Core | `reviewer` | VAS Reviewer Agent | `reasoning_agent` | review, critique, quality_gate |
| 5 | A — Core | `verification` | VAS Verification Agent | `deterministic_service` | verification, evidence_receipts |
| 6 | B — Tool | `tool_router` | VAS Tool Router | `deterministic_service` | tool_discovery, schema_validation |
| 7 | B — Tool | `api_integration` | VAS API Integration Agent | `reasoning_agent` | rest_api, external_integration |
| 8 | B — Tool | `mcp_integration` | VAS MCP Integration Agent | `deterministic_service` | mcp_discovery, mcp_bridge |
| 9 | B — Tool | `recovery` | VAS Recovery Agent | `reasoning_agent` | failure_recovery, replanning |
| 10 | C — Research | `web_research` | VAS Web Research Agent | `reasoning_agent` | web_research, source_retrieval |
| 11 | C — Research | `document_research` | VAS Document Research Agent | `reasoning_agent` | document_research, rag_retrieval |
| 12 | C — Research | `fact_checking` | VAS Fact-Checking Agent | `reasoning_agent` | fact_checking, contradiction_detection, citation_validation |
| 13 | C — Research | `knowledge_graph` | VAS Knowledge Graph Agent | `deterministic_service` | entity_extraction, knowledge_graph |
| 14 | C — Research | `report_writer` | VAS Report Writer Agent | `reasoning_agent` | report_writing, markdown_export |
| 15 | D — Coding/DevOps | `code_analysis` | VAS Code Analysis Agent | `reasoning_agent` | code_analysis, architecture_review |
| 16 | D — Coding/DevOps | `debugging` | VAS Debugging Agent | `reasoning_agent` | debugging, patch_proposal |
| 17 | D — Coding/DevOps | `test_generation` | VAS Test Generation Agent | `reasoning_agent` | test_generation, regression_design |
| 18 | D — Coding/DevOps | `code_reviewer` | VAS Code Reviewer Agent | `reasoning_agent` | code_review, pr_review |
| 19 | D — Coding/DevOps | `devops` | VAS DevOps Agent | `reasoning_agent` | ci_triage, devops_analysis |
| 20 | D — Coding/DevOps | `security_analysis` | VAS Security Analysis Agent | `reasoning_agent` | security_review, secret_scanning |
| 21 | E — Business | `workflow_designer` | VAS Workflow Designer Agent | `reasoning_agent` | workflow_design, dag_validation |
| 22 | E — Business | `business_process` | VAS Business Process Agent | `reasoning_agent` | business_automation, invoice_validation, onboarding |
| 23 | E — Business | `document_processing` | VAS Document Processing Agent | `reasoning_agent` | invoice_extraction, structured_extraction |
| 24 | E — Business | `scheduling_service` | VAS Scheduling Service | `deterministic_service` | scheduling, recurrence, deduplication |
| 25 | F — Personal | `memory_agent` | VAS Memory Agent | `deterministic_service` | memory_retrieval, memory_management |
| 26 | F — Personal | `calendar_agent` | VAS Calendar Agent | `reasoning_agent` | calendar_lookup, schedule_coordination |
| 27 | F — Personal | `productivity` | VAS Productivity Agent | `reasoning_agent` | daily_planning, task_prioritization, morning_briefing |
| 28 | F — Personal | `goal_management` | VAS Goal Management Agent | `reasoning_agent` | goal_tracking, progress_adaptation |
| 29 | F — Personal | `notification_service` | VAS Notification Service | `deterministic_service` | notifications, quiet_hours |
| 30 | G — Analytics | `data_processing` | VAS Data Processing Agent | `deterministic_service` | csv_profiling, schema_discovery |
| 31 | G — Analytics | `sql_agent` | VAS SQL Agent | `reasoning_agent` | nl_to_sql, readonly_query |
| 32 | G — Analytics | `statistical_analysis` | VAS Statistical Analysis Agent | `deterministic_service` | statistics, aggregation |
| 33 | G — Analytics | `visualization` | VAS Visualization Agent | `deterministic_service` | chart_generation, recharts_spec |
| 34 | G — Analytics | `anomaly_detection` | VAS Anomaly Detection Agent | `deterministic_service` | anomaly_detection, outlier_analysis |
| 35 | H — Safety | `risk_assessment` | VAS Risk Assessment Agent | `reasoning_agent` | risk_assessment |
| 36 | H — Safety | `policy_enforcement` | VAS Policy Enforcement Service | `deterministic_service` | policy_enforcement, rbac, ssrf_guard |
| 37 | H — Safety | `approval_management` | VAS Approval Management Service | `deterministic_service` | human_approvals, single_use_consume |
| 38 | H — Safety | `audit_compliance` | VAS Audit and Compliance Service | `deterministic_service` | audit_logging, hash_chain, secret_redaction |
| 39 | I — Multimodal | `voice_agent` | VAS Voice Agent | `reasoning_agent` | speech_to_text, text_to_speech, voice_fallback |
| 40 | I — Multimodal | `vision_agent` | VAS Vision Agent | `reasoning_agent` | image_inspection, visual_analysis |
| 41 | I — Multimodal | `document_understanding` | VAS Document Understanding Agent | `reasoning_agent` | pdf_extraction, structured_intent |
| 42 | I — Multimodal | `context_fusion` | VAS Context Fusion Agent | `reasoning_agent` | multimodal_fusion, intent_normalization |
