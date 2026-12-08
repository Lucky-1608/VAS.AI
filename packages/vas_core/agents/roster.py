"""Complete 42-role VAS Specialist Registry across Categories A-I (Sections 9 & 10).

Honest architectural note:
- Reasoning roles (`execution_kind="reasoning_agent"`) are activated on demand through VASBrain / MultiAgentOrchestrator.
- Deterministic roles (`execution_kind="deterministic_service"`) map to Python services (PolicyEngine, ApprovalService,
  Scheduler, SQLGlot/DuckDB validator, EventBus) rather than artificial LLM wrappers.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal


@dataclass(frozen=True)
class AgentSpec:
    id: str
    role: str
    display_name: str
    category: str
    category_name: str
    execution_kind: Literal["reasoning_agent", "deterministic_service"]
    purpose: str
    system_instructions: str
    capabilities: frozenset[str]
    authorized_tools: frozenset[str]
    required_permissions: frozenset[str]
    allowed_data_scopes: frozenset[str]
    handoff_targets: frozenset[str]
    preferred_capabilities: frozenset[str] = field(default_factory=lambda: frozenset({"chat"}))
    input_schema: str = "GoalEnvelopeV1"
    output_schema: str = "ArtifactEnvelopeV1"
    max_execution_seconds: int = 45
    max_turns: int = 3
    token_budget: int = 10000
    memory_scope: str = "scoped_task"
    error_policy: str = "bounded_retry_then_escalate"
    evaluation_criteria: tuple[str, ...] = ("evidence_grounded", "schema_valid", "policy_compliant")
    can_grant_permissions: bool = False


def _role(
    idx: int,
    role: str,
    name: str,
    cat: str,
    cat_name: str,
    kind: Literal["reasoning_agent", "deterministic_service"],
    purpose: str,
    caps: list[str],
    tools: list[str],
    handoffs: list[str],
    *,
    perms: list[str] | None = None,
    scopes: list[str] | None = None,
    max_turns: int = 3,
    token_budget: int = 10000,
) -> AgentSpec:
    return AgentSpec(
        id=f"vas-{cat.lower()}-{idx:02d}-{role}",
        role=role,
        display_name=name,
        category=cat,
        category_name=cat_name,
        execution_kind=kind,
        purpose=purpose,
        system_instructions=f"You are {name}. {purpose} Operate strictly within your tool allowlist and evidence policy.",
        capabilities=frozenset(caps),
        authorized_tools=frozenset(tools),
        required_permissions=frozenset(perms or ["tools:execute_low"]),
        allowed_data_scopes=frozenset(scopes or ["scoped_task"]),
        handoff_targets=frozenset(handoffs),
        max_turns=max_turns,
        token_budget=token_budget if kind == "reasoning_agent" else 0,
    )


_ALL_42_SPECS: list[AgentSpec] = [
    # Category A — Core intelligence (1-5)
    _role(1, "master_orchestrator", "VAS Master Orchestrator", "A", "Core intelligence", "deterministic_service",
          "Coordinates specialist activation, DAG execution state, handoffs, and budgets.",
          ["orchestration", "handoff_routing", "dag_execution"], ["task_db_lookup"], ["planner", "specialist", "reviewer"]),
    _role(2, "planner", "VAS Planning Agent", "A", "Core intelligence", "reasoning_agent",
          "Decomposes complex natural-language goals into editable dependency-aware DAG plans and acceptance criteria.",
          ["planning", "goal_decomposition", "dag_design"], ["document_search", "task_db_lookup", "calendar_lookup"], ["specialist", "web_research", "document_research"], max_turns=2, token_budget=8000),
    _role(3, "specialist", "VAS Execution Agent", "A", "Core intelligence", "reasoning_agent",
          "Coordinates authorized tool execution and drafts evidence-backed deliverables.",
          ["execution", "tool_use", "synthesis"], ["document_search", "task_db_lookup", "safe_calculator", "calendar_lookup", "task_mutate", "calendar_schedule"], ["reviewer", "verification"], max_turns=3, token_budget=16000),
    _role(4, "reviewer", "VAS Evidence Checklist", "A", "Core intelligence", "deterministic_service",
          "Checks required tool-presence and workflow flags with deterministic rules; does not perform independent model critique.",
          ["review", "evidence_checklist", "quality_gate"], ["document_search", "task_db_lookup"], ["specialist", "verification", "final"], max_turns=3, token_budget=10000),
    _role(5, "verification", "VAS Verification Agent", "A", "Core intelligence", "deterministic_service",
          "Checks action outcomes against independent read-after-write evidence and records hash-chained receipts.",
          ["verification", "evidence_receipts"], [], ["final"]),

    # Category B — Tool intelligence (6-9)
    _role(6, "tool_router", "VAS Tool Router", "B", "Tool intelligence", "deterministic_service",
          "Discovers and filters schema-validated registered tools by actor permissions and model capabilities.",
          ["tool_discovery", "schema_validation"], [], ["specialist"]),
    _role(7, "api_integration", "VAS API Integration Agent", "B", "Tool intelligence", "reasoning_agent",
          "Coordinates allowlisted external REST API operations with SSRF validation.",
          ["rest_api", "external_integration"], ["document_search"], ["verification"]),
    _role(8, "mcp_integration", "VAS MCP Integration Agent", "B", "Tool intelligence", "deterministic_service",
          "Manages explicit trusted MCP server registration and least-privilege tool discovery.",
          ["mcp_discovery", "mcp_bridge"], [], ["tool_router"]),
    _role(9, "recovery", "VAS Recovery Agent", "B", "Tool intelligence", "reasoning_agent",
          "Diagnoses transient failures, selects safe fallback providers/tools, and proposes bounded replans.",
          ["failure_recovery", "replanning"], ["task_db_lookup"], ["planner", "master_orchestrator"]),

    # Category C — Research and knowledge (10-14)
    _role(10, "web_research", "VAS Web Research Agent", "C", "Research and knowledge", "reasoning_agent",
          "Retrieves and normalizes permitted public web or curated reference sources with SSRF protection.",
          ["web_research", "source_retrieval"], ["document_search"], ["fact_checking", "report_writer"]),
    _role(11, "document_research", "VAS Document Research Service", "C", "Research and knowledge", "deterministic_service",
          "Retrieves relevant uploaded text and curated snapshots by lexical overlap and creates excerpt reports without model synthesis.",
          ["document_research", "rag_retrieval"], ["document_search"], ["fact_checking", "knowledge_graph", "report_writer"]),
    _role(12, "fact_checking", "VAS Fact-Checking Agent", "C", "Research and knowledge", "reasoning_agent",
          "Validates claim-level citations against retrieved excerpts and flags contradictions across sources.",
          ["fact_checking", "contradiction_detection", "citation_validation"], ["document_search"], ["report_writer", "reviewer"]),
    _role(13, "knowledge_graph", "VAS Knowledge Graph Agent", "C", "Research and knowledge", "deterministic_service",
          "Extracts provenance-backed entity and relationship triples from retrieved research sources.",
          ["entity_extraction", "knowledge_graph"], ["document_search"], ["report_writer"]),
    _role(14, "report_writer", "VAS Report Writer Agent", "C", "Research and knowledge", "reasoning_agent",
          "Produces structured research reports with executive summary, cited findings, conflicts, and limitations.",
          ["report_writing", "markdown_export"], ["document_search"], ["reviewer"]),

    # Category D — Coding and DevOps (15-20)
    _role(15, "code_analysis", "VAS Static Code Checks", "D", "Coding and DevOps", "deterministic_service",
          "Checks supplied source snapshots with deterministic patterns and file/line references without executing or modifying code.",
          ["code_analysis", "architecture_review"], ["document_search"], ["debugging", "code_reviewer"]),
    _role(16, "debugging", "VAS Debugging Agent", "D", "Coding and DevOps", "reasoning_agent",
          "Diagnoses deterministic bugs and produces unified diff patch proposals with file/line evidence.",
          ["debugging", "patch_proposal"], ["document_search"], ["test_generation", "code_reviewer"]),
    _role(17, "test_generation", "VAS Test Generation Agent", "D", "Coding and DevOps", "reasoning_agent",
          "Generates targeted regression test cases for diagnosed defects without auto-executing untrusted code.",
          ["test_generation", "regression_design"], ["document_search"], ["code_reviewer"]),
    _role(18, "code_reviewer", "VAS Code Reviewer Agent", "D", "Coding and DevOps", "reasoning_agent",
          "Performs independent read-only PR code review verifying exact line ranges and false-positive notes.",
          ["code_review", "pr_review"], ["document_search"], ["security_analysis", "reviewer"]),
    _role(19, "devops", "VAS DevOps Agent", "D", "Coding and DevOps", "reasoning_agent",
          "Triages CI/CD failure logs, container configuration, and deployment readiness.",
          ["ci_triage", "devops_analysis"], ["document_search"], ["debugging", "reviewer"]),
    _role(20, "security_analysis", "VAS Security Analysis Agent", "D", "Coding and DevOps", "reasoning_agent",
          "Performs defensive static security analysis (SQLi, secret leaks, unsafe execution, injection comments).",
          ["security_review", "secret_scanning"], ["document_search"], ["reviewer"]),

    # Category E — Business automation (21-24)
    _role(21, "workflow_designer", "VAS Workflow Designer Agent", "E", "Business automation", "reasoning_agent",
          "Constructs versioned, allowlisted executable business workflows with validation rules.",
          ["workflow_design", "dag_validation"], ["document_search"], ["business_process"]),
    _role(22, "business_process", "VAS Business Process Service", "E", "Business automation", "deterministic_service",
          "Coordinates onboarding, invoice validation, and document approval decisions with human escalation.",
          ["business_automation", "invoice_validation", "onboarding"], ["safe_calculator", "document_search"], ["approval_management", "reviewer"]),
    _role(23, "document_processing", "VAS Document Processing Agent", "E", "Business automation", "reasoning_agent",
          "Extracts structured fields (vendors, amounts, deadlines, scopes) from uploaded business documents.",
          ["invoice_extraction", "structured_extraction"], ["document_search"], ["business_process"]),
    _role(24, "scheduling_service", "VAS Scheduling Service", "E", "Business automation", "deterministic_service",
          "Manages durable timezone-aware scheduled jobs and recurring workflows across restarts.",
          ["scheduling", "recurrence", "deduplication"], [], ["notification_service"]),

    # Category F — Personal intelligence (25-29)
    _role(25, "memory_agent", "VAS Memory Agent", "F", "Personal intelligence", "deterministic_service",
          "Manages permission-scoped personal memory categories, provenance, retention, and deletion.",
          ["memory_retrieval", "memory_management"], [], ["productivity", "goal_management"]),
    _role(26, "calendar_agent", "VAS Calendar Agent", "F", "Personal intelligence", "reasoning_agent",
          "Checks authorized local/configured calendar events and prepares conflict-free schedule proposals.",
          ["calendar_lookup", "schedule_coordination"], ["calendar_lookup", "calendar_schedule"], ["productivity", "approval_management"]),
    _role(27, "productivity", "VAS Productivity Agent", "F", "Personal intelligence", "reasoning_agent",
          "Organizes tasks, priorities, morning briefings, and adaptive daily/weekly schedules.",
          ["daily_planning", "task_prioritization", "morning_briefing"], ["task_db_lookup", "calendar_lookup", "safe_calculator", "task_mutate"], ["reviewer"]),
    _role(28, "goal_management", "VAS Goal Management Agent", "F", "Personal intelligence", "reasoning_agent",
          "Tracks long-term goals, milestones, completion percentages, and adaptive progress adjustments.",
          ["goal_tracking", "progress_adaptation"], ["task_db_lookup", "safe_calculator"], ["productivity"]),
    _role(29, "notification_service", "VAS Notification Service", "F", "Personal intelligence", "deterministic_service",
          "Delivers opt-in reminders respecting quiet hours and recording honest delivery status.",
          ["notifications", "quiet_hours"], [], ["final"]),

    # Category G — Data analytics (30-34)
    _role(30, "data_processing", "VAS Data Processing Agent", "G", "Data analytics", "deterministic_service",
          "Profiles uploaded CSV/tabular datasets, infers schemas, detects missing values, and enforces size limits.",
          ["csv_profiling", "schema_discovery"], [], ["sql_agent", "statistical_analysis"]),
    _role(31, "sql_agent", "VAS SQL Agent", "G", "Data analytics", "reasoning_agent",
          "Converts analytical questions into SQLGlot-validated single read-only SELECT queries over scoped datasets.",
          ["nl_to_sql", "readonly_query"], ["safe_calculator"], ["statistical_analysis", "visualization"]),
    _role(32, "statistical_analysis", "VAS Statistical Analysis Agent", "G", "Data analytics", "deterministic_service",
          "Performs deterministic aggregations, summary statistics, and verified calculations via Polars/DuckDB.",
          ["statistics", "aggregation"], ["safe_calculator"], ["visualization", "anomaly_detection"]),
    _role(33, "visualization", "VAS Visualization Agent", "G", "Data analytics", "deterministic_service",
          "Generates validated Recharts chart specifications strictly bound to actual computed query rows.",
          ["chart_generation", "recharts_spec"], [], ["report_writer"]),
    _role(34, "anomaly_detection", "VAS Anomaly Detection Agent", "G", "Data analytics", "deterministic_service",
          "Identifies statistical numeric outliers (z-score / IQR) and missing-value anomalies in datasets.",
          ["anomaly_detection", "outlier_analysis"], [], ["report_writer"]),

    # Category H — Safety and governance (35-38)
    _role(35, "risk_assessment", "VAS Risk Assessment Agent", "H", "Safety and governance", "reasoning_agent",
          "Provides advisory risk hints (can only escalate risk, never downgrade deterministic policy).",
          ["risk_assessment"], [], ["policy_enforcement"]),
    _role(36, "policy_enforcement", "VAS Policy Enforcement Service", "H", "Safety and governance", "deterministic_service",
          "Deterministically enforces default-deny tool authorization, tenant isolation, SSRF, and risk levels.",
          ["policy_enforcement", "rbac", "ssrf_guard"], [], ["approval_management"]),
    _role(37, "approval_management", "VAS Approval Management Service", "H", "Safety and governance", "deterministic_service",
          "Manages durable single-use SHA-256 payload-bound human approvals and prevents replay or tampering.",
          ["human_approvals", "single_use_consume"], [], ["verification"]),
    _role(38, "audit_compliance", "VAS Audit and Compliance Service", "H", "Safety and governance", "deterministic_service",
          "Persists redacted audit trails, hash-chained events, and tamper-evident evidence receipts.",
          ["audit_logging", "hash_chain", "secret_redaction"], [], ["final"]),

    # Category I — Multimodal intelligence (39-42)
    _role(39, "voice_agent", "VAS Voice Agent", "I", "Multimodal intelligence", "reasoning_agent",
          "Handles push-to-talk speech transcription, editable transcripts, TTS controls, and text fallback.",
          ["speech_to_text", "text_to_speech", "voice_fallback"], ["task_db_lookup", "safe_calculator"], ["context_fusion"]),
    _role(40, "vision_agent", "VAS Vision Agent", "I", "Multimodal intelligence", "reasoning_agent",
          "Inspects uploaded images locally (dimensions/EXIF stripping) with explicit cloud opt-in only.",
          ["image_inspection", "visual_analysis"], ["document_search"], ["context_fusion"]),
    _role(41, "document_understanding", "VAS Document Understanding Agent", "I", "Multimodal intelligence", "reasoning_agent",
          "Extracts page-indexed text, deadlines, budgets, and editable StructuredIntents from PDFs/docs.",
          ["pdf_extraction", "structured_intent"], ["document_search", "safe_calculator"], ["context_fusion"]),
    _role(42, "context_fusion", "VAS Context Fusion Agent", "I", "Multimodal intelligence", "reasoning_agent",
          "Fuses text, document, image, and spoken context into one unified confirmed intent for execution.",
          ["multimodal_fusion", "intent_normalization"], ["document_search", "task_db_lookup", "calendar_lookup", "safe_calculator"], ["planner", "specialist"]),
]

# Backward-compatible aliases so existing orchestrator/tests continue seamlessly
AGENT_ROSTER: dict[str, AgentSpec] = {spec.role: spec for spec in _ALL_42_SPECS}
AGENT_ROSTER["researcher"] = AGENT_ROSTER["document_research"]


class AgentRegistry:
    """On-demand discovery, health tracking, and capability routing for all 42 logical VAS roles."""

    def __init__(self, specs: list[AgentSpec] | None = None) -> None:
        self._specs: dict[str, AgentSpec] = {s.role: s for s in (specs or _ALL_42_SPECS)}

    def count(self) -> int:
        return len(self._specs)

    def get(self, role: str) -> AgentSpec | None:
        if role == "researcher":
            return self._specs.get("document_research")
        return self._specs.get(role)

    def discover_by_capability(self, capability: str) -> list[AgentSpec]:
        return [s for s in self._specs.values() if capability in s.capabilities]

    def discover_by_category(self, category: str) -> list[AgentSpec]:
        return [s for s in self._specs.values() if s.category.upper() == category.upper()]

    def list_specs(self, *, category: str | None = None, execution_kind: str | None = None) -> list[dict[str, object]]:
        items = list(self._specs.values())
        if category:
            items = [s for s in items if s.category.upper() == category.upper()]
        if execution_kind:
            items = [s for s in items if s.execution_kind == execution_kind]
        return [
            {
                "id": s.id,
                "role": s.role,
                "display_name": s.display_name,
                "category": s.category,
                "category_name": s.category_name,
                "execution_kind": s.execution_kind,
                "purpose": s.purpose,
                "capabilities": sorted(s.capabilities),
                "authorized_tools": sorted(s.authorized_tools),
                "required_permissions": sorted(s.required_permissions),
                "allowed_data_scopes": sorted(s.allowed_data_scopes),
                "handoff_targets": sorted(s.handoff_targets),
                "input_schema": s.input_schema,
                "output_schema": s.output_schema,
                "max_execution_seconds": s.max_execution_seconds,
                "max_turns": s.max_turns,
                "token_budget": s.token_budget,
                "memory_scope": s.memory_scope,
                "error_policy": s.error_policy,
                "evaluation_criteria": list(s.evaluation_criteria),
                "can_grant_permissions": s.can_grant_permissions,
                "health_status": "ready",
            }
            for s in items
        ]


_default_agent_registry = AgentRegistry()


def get_agent_registry() -> AgentRegistry:
    return _default_agent_registry


def list_agent_specs(category: str | None = None, execution_kind: str | None = None) -> list[dict[str, object]]:
    return _default_agent_registry.list_specs(category=category, execution_kind=execution_kind)
