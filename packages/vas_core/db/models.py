"""SQLAlchemy 2.0 ORM models for VAS OS (Core + Themes 1-11)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from vas_core.db.base import Base, TenantScopedMixin, TimestampMixin, new_uuid


# ---------------------------------------------------------------------------
# Phase 01: Identity, Tenants, Sessions, Projects, Integrations
# ---------------------------------------------------------------------------
class Tenant(Base, TimestampMixin):
    __tablename__ = "tenants"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    slug: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class User(Base, TimestampMixin):
    __tablename__ = "users"
    __table_args__ = (UniqueConstraint("tenant_id", "email", name="uq_users_tenant_email"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    tenant_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False
    )
    email: Mapped[str] = mapped_column(String(255), index=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(32), default="member", nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), default="UTC", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    proactive_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    memory_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    quiet_hours_start: Mapped[int] = mapped_column(Integer, default=22, nullable=False)
    quiet_hours_end: Mapped[int] = mapped_column(Integer, default=7, nullable=False)
    customer_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    is_guest: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class RefreshToken(Base, TimestampMixin):
    __tablename__ = "refresh_tokens"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True, nullable=False)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    token_hash: Mapped[str] = mapped_column(String(128), unique=True, index=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    replaced_by_id: Mapped[str | None] = mapped_column(String(36), nullable=True)


class Project(Base, TenantScopedMixin):
    __tablename__ = "projects"

    owner_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    domain: Mapped[str] = mapped_column(String(64), default="general", nullable=False)


class IntegrationAccount(Base, TenantScopedMixin):
    __tablename__ = "integration_accounts"

    owner_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)
    provider: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    label: Mapped[str] = mapped_column(String(120), nullable=False)
    scopes: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    encrypted_credentials: Mapped[str] = mapped_column(Text, default="", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="configured", nullable=False)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


# ---------------------------------------------------------------------------
# Phases 03-06: Goals, Plans, Runs, Steps, Events, Tools, Approvals, Evidence, Agents
# ---------------------------------------------------------------------------
class Goal(Base, TenantScopedMixin):
    __tablename__ = "goals"

    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), index=True, nullable=False)
    project_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("projects.id"), nullable=True)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    domain: Mapped[str] = mapped_column(String(64), default="autonomous", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="planned", nullable=False)
    active_plan_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)


class PlanVersion(Base, TenantScopedMixin):
    __tablename__ = "plan_versions"
    __table_args__ = (UniqueConstraint("goal_id", "version", name="uq_plan_goal_version"),)

    goal_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("goals.id", ondelete="CASCADE"), index=True, nullable=False
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    created_by: Mapped[str] = mapped_column(String(36), nullable=False)
    summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    steps_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    provenance_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    clarifications_needed: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    is_approved_to_run: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class Run(Base, TenantScopedMixin):
    __tablename__ = "runs"

    goal_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("goals.id", ondelete="CASCADE"), index=True, nullable=False
    )
    plan_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), index=True, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="pending", index=True, nullable=False)
    outcome: Mapped[str] = mapped_column(String(32), default="unverified", nullable=False)
    replan_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_replans: Mapped[int] = mapped_column(Integer, default=2, nullable=False)
    max_steps: Mapped[int] = mapped_column(Integer, default=16, nullable=False)
    token_budget: Mapped[int] = mapped_column(Integer, default=50000, nullable=False)
    tokens_used: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    paused: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    final_summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    report_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class RunStep(Base, TenantScopedMixin):
    __tablename__ = "run_steps"
    __table_args__ = (UniqueConstraint("run_id", "step_key", name="uq_run_step_key"),)

    run_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("runs.id", ondelete="CASCADE"), index=True, nullable=False
    )
    step_key: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    expected_output: Mapped[str] = mapped_column(Text, default="", nullable=False)
    depends_on: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    agent_role: Mapped[str] = mapped_column(String(64), default="specialist", nullable=False)
    tool_hint: Mapped[str | None] = mapped_column(String(128), nullable=True)
    tool_args_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    risk_preview: Mapped[str] = mapped_column(String(32), default="low", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="pending", index=True, nullable=False)
    outcome: Mapped[str] = mapped_column(String(32), default="unverified", nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_attempts: Mapped[int] = mapped_column(Integer, default=2, nullable=False)
    lease_owner: Mapped[str | None] = mapped_column(String(64), nullable=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    idempotency_key: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    output_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    error_message: Mapped[str] = mapped_column(Text, default="", nullable=False)
    approval_id: Mapped[str | None] = mapped_column(String(36), nullable=True)


class StepAttempt(Base, TenantScopedMixin):
    __tablename__ = "step_attempts"

    run_id: Mapped[str] = mapped_column(String(36), ForeignKey("runs.id", ondelete="CASCADE"), index=True, nullable=False)
    step_id: Mapped[str] = mapped_column(String(36), ForeignKey("run_steps.id", ondelete="CASCADE"), index=True, nullable=False)
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False)
    worker_id: Mapped[str] = mapped_column(String(64), default="inline", nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    error_category: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    error_detail: Mapped[str] = mapped_column(Text, default="", nullable=False)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class RunEvent(Base, TenantScopedMixin):
    __tablename__ = "run_events"
    __table_args__ = (Index("ix_run_events_run_seq", "run_id", "seq"),)

    run_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("runs.id", ondelete="CASCADE"), index=True, nullable=False
    )
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    step_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    event_type: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    actor_role: Mapped[str] = mapped_column(String(64), default="runtime", nullable=False)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    prev_hash: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    event_hash: Mapped[str] = mapped_column(String(64), default="", nullable=False)


class ToolInvocation(Base, TenantScopedMixin):
    __tablename__ = "tool_invocations"

    run_id: Mapped[str | None] = mapped_column(String(36), index=True, nullable=True)
    step_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    actor_id: Mapped[str] = mapped_column(String(36), nullable=False)
    tool_name: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    tool_version: Mapped[str] = mapped_column(String(32), default="1.0.0", nullable=False)
    risk_level: Mapped[str] = mapped_column(String(32), default="low", nullable=False)
    args_redacted_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    output_redacted_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    outcome: Mapped[str] = mapped_column(String(32), default="unverified", nullable=False)
    error_category: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    attempt: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    evidence_id: Mapped[str | None] = mapped_column(String(36), nullable=True)


class ApprovalRequest(Base, TenantScopedMixin):
    __tablename__ = "approval_requests"

    run_id: Mapped[str | None] = mapped_column(String(36), index=True, nullable=True)
    step_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    requester_id: Mapped[str] = mapped_column(String(36), index=True, nullable=False)
    tool_name: Mapped[str] = mapped_column(String(128), nullable=False)
    tool_version: Mapped[str] = mapped_column(String(32), default="1.0.0", nullable=False)
    policy_version: Mapped[str] = mapped_column(String(32), default="2026.1", nullable=False)
    risk_level: Mapped[str] = mapped_column(String(32), nullable=False)
    target: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    destination: Mapped[str] = mapped_column(String(255), default="local", nullable=False)
    canonical_payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    action_hash: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    preview_text: Mapped[str] = mapped_column(Text, default="", nullable=False)
    required_role: Mapped[str] = mapped_column(String(32), default="member", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="pending", index=True, nullable=False)
    decided_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    decision_reason: Mapped[str] = mapped_column(Text, default="", nullable=False)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class EvidenceReceipt(Base, TenantScopedMixin):
    __tablename__ = "evidence_receipts"

    run_id: Mapped[str | None] = mapped_column(String(36), index=True, nullable=True)
    step_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    tool_invocation_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    approval_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    action_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    outcome: Mapped[str] = mapped_column(String(32), nullable=False)
    verification_method: Mapped[str] = mapped_column(String(64), default="none", nullable=False)
    observed_evidence_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    prev_hash: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    receipt_hash: Mapped[str] = mapped_column(String(64), index=True, nullable=False)


class Artifact(Base, TenantScopedMixin):
    __tablename__ = "artifacts"

    owner_id: Mapped[str] = mapped_column(String(36), index=True, nullable=False)
    run_id: Mapped[str | None] = mapped_column(String(36), index=True, nullable=True)
    domain: Mapped[str] = mapped_column(String(64), default="general", nullable=False)
    kind: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(128), default="text/plain", nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    storage_path: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    content_text: Mapped[str] = mapped_column(Text, default="", nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


class AgentRun(Base, TenantScopedMixin):
    __tablename__ = "agent_runs"

    run_id: Mapped[str] = mapped_column(String(36), ForeignKey("runs.id", ondelete="CASCADE"), index=True, nullable=False)
    agent_role: Mapped[str] = mapped_column(String(64), nullable=False)
    turn_index: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="completed", nullable=False)
    summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    output_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    verdict: Mapped[str | None] = mapped_column(String(32), nullable=True)
    issues_json: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    tokens_used: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class HandoffRecord(Base, TenantScopedMixin):
    __tablename__ = "handoff_records"

    run_id: Mapped[str] = mapped_column(String(36), ForeignKey("runs.id", ondelete="CASCADE"), index=True, nullable=False)
    from_role: Mapped[str] = mapped_column(String(64), nullable=False)
    to_role: Mapped[str] = mapped_column(String(64), nullable=False)
    turn_index: Mapped[int] = mapped_column(Integer, nullable=False)
    rationale: Mapped[str] = mapped_column(Text, default="", nullable=False)
    artifact_ids: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


# ---------------------------------------------------------------------------
# Theme 7: Personal Workspace (Memory, Goals, Tasks, Proactive Reminders)
# ---------------------------------------------------------------------------
class MemoryEntry(Base, TenantScopedMixin):
    __tablename__ = "memory_entries"

    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    memory_type: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    key: Mapped[str] = mapped_column(String(120), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str] = mapped_column(String(64), default="user_confirmed", nullable=False)
    provenance: Mapped[str] = mapped_column(String(255), default="direct_entry", nullable=False)
    confidence: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    user_confirmed: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    consent_granted: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    visibility: Mapped[str] = mapped_column(String(32), default="private", nullable=False)
    embedding_model: Mapped[str | None] = mapped_column(String(64), nullable=True)
    embedding_dim: Mapped[int | None] = mapped_column(Integer, nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PersonalTask(Base, TenantScopedMixin):
    __tablename__ = "personal_tasks"

    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    category: Mapped[str] = mapped_column(String(64), default="study", nullable=False)
    priority: Mapped[int] = mapped_column(Integer, default=2, nullable=False)
    estimated_minutes: Mapped[int] = mapped_column(Integer, default=45, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="todo", index=True, nullable=False)
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ScheduledReminder(Base, TenantScopedMixin):
    __tablename__ = "scheduled_reminders"

    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    channel: Mapped[str] = mapped_column(String(32), default="in_app", nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), default="UTC", nullable=False)
    recurrence: Mapped[str] = mapped_column(String(32), default="once", nullable=False)
    scheduled_for: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True, nullable=False)
    dedup_key: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="scheduled", index=True, nullable=False)
    delivery_status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False)
    fired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CalendarEvent(Base, TenantScopedMixin):
    __tablename__ = "calendar_events"

    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True, nullable=False)
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), default="UTC", nullable=False)
    source: Mapped[str] = mapped_column(String(32), default="local_calendar", nullable=False)


class Conversation(Base, TenantScopedMixin):
    __tablename__ = "conversations"

    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(240), default="VAS Conversation", nullable=False)
    last_mode: Mapped[str] = mapped_column(String(32), default="conversational", nullable=False)


class ConversationMessage(Base, TenantScopedMixin):
    __tablename__ = "conversation_messages"

    conversation_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("conversations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    role: Mapped[str] = mapped_column(String(32), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    mode: Mapped[str] = mapped_column(String(32), default="conversational", nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


class SystemEvent(Base, TenantScopedMixin):
    __tablename__ = "system_events"

    correlation_id: Mapped[str] = mapped_column(String(64), index=True, default="", nullable=False)
    event_type: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    schema_version: Mapped[str] = mapped_column(String(16), default="1.0", nullable=False)
    actor_id: Mapped[str] = mapped_column(String(36), default="", nullable=False)
    actor_role: Mapped[str] = mapped_column(String(64), default="vas_brain", nullable=False)
    dedup_key: Mapped[str | None] = mapped_column(String(128), unique=True, nullable=True)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


# ---------------------------------------------------------------------------
# Theme 4: Research & Knowledge Lab
# ---------------------------------------------------------------------------
class ResearchSession(Base, TenantScopedMixin):
    __tablename__ = "research_sessions"

    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), index=True, nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    audience: Mapped[str] = mapped_column(String(120), default="developer", nullable=False)
    subquestions_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    report_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    contradictions_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    open_questions_json: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="completed", nullable=False)


class ResearchSource(Base, TenantScopedMixin):
    __tablename__ = "research_sources"

    session_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("research_sessions.id", ondelete="CASCADE"), index=True, nullable=False
    )
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    url: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    excerpt: Mapped[str] = mapped_column(Text, nullable=False)
    page_or_section: Mapped[str] = mapped_column(String(64), default="section-1", nullable=False)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="retrieved", nullable=False)


# ---------------------------------------------------------------------------
# Theme 5: Coding & DevOps Review Studio
# ---------------------------------------------------------------------------
class CodeReviewSession(Base, TenantScopedMixin):
    __tablename__ = "code_review_sessions"

    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), index=True, nullable=False)
    repo_name: Mapped[str] = mapped_column(String(180), nullable=False)
    commit_sha: Mapped[str] = mapped_column(String(64), nullable=False)
    pr_title: Mapped[str] = mapped_column(String(240), default="", nullable=False)
    source_files_json: Mapped[dict[str, str]] = mapped_column(JSON, default=dict, nullable=False)
    ci_log_text: Mapped[str] = mapped_column(Text, default="", nullable=False)
    findings_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    suggested_tests_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    proposed_patch: Mapped[str] = mapped_column(Text, default="", nullable=False)
    patch_approval_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="reviewed_readonly", nullable=False)


# ---------------------------------------------------------------------------
# Theme 6: Workflow & Business Automation Studio
# ---------------------------------------------------------------------------
class WorkflowDefinition(Base, TenantScopedMixin):
    __tablename__ = "workflow_definitions"
    __table_args__ = (UniqueConstraint("tenant_id", "slug", "version", name="uq_wf_tenant_slug_ver"),)

    slug: Mapped[str] = mapped_column(String(96), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    trigger_type: Mapped[str] = mapped_column(String(32), default="form", nullable=False)
    steps_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    published: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_by: Mapped[str] = mapped_column(String(36), nullable=False)


class WorkflowRun(Base, TenantScopedMixin):
    __tablename__ = "workflow_runs"
    __table_args__ = (UniqueConstraint("tenant_id", "idempotency_key", name="uq_wfrun_tenant_idem"),)

    definition_id: Mapped[str] = mapped_column(String(36), ForeignKey("workflow_definitions.id"), nullable=False)
    submitted_by: Mapped[str] = mapped_column(String(36), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="pending", index=True, nullable=False)
    input_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    extracted_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    decision_reason: Mapped[str] = mapped_column(Text, default="", nullable=False)
    escalation_reason: Mapped[str] = mapped_column(Text, default="", nullable=False)
    approval_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    crm_record_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    trace_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)


class CrmRecord(Base, TenantScopedMixin):
    __tablename__ = "crm_records"

    client_name: Mapped[str] = mapped_column(String(160), nullable=False)
    client_email: Mapped[str] = mapped_column(String(255), nullable=False)
    company: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    project_scope: Mapped[str] = mapped_column(Text, default="", nullable=False)
    budget_band: Mapped[str] = mapped_column(String(64), default="unspecified", nullable=False)
    classification: Mapped[str] = mapped_column(String(64), default="general", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="draft", nullable=False)
    draft_plan_json: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    draft_email_text: Mapped[str] = mapped_column(Text, default="", nullable=False)


# ---------------------------------------------------------------------------
# Theme 9: Read-Only Data & Analytics Studio
# ---------------------------------------------------------------------------
class AnalyticsDataset(Base, TenantScopedMixin):
    __tablename__ = "analytics_datasets"

    owner_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    table_name: Mapped[str] = mapped_column(String(96), nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    storage_path: Mapped[str] = mapped_column(String(500), nullable=False)
    row_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    columns_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    profile_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


class AnalyticsQueryRun(Base, TenantScopedMixin):
    __tablename__ = "analytics_query_runs"

    dataset_id: Mapped[str] = mapped_column(String(36), ForeignKey("analytics_datasets.id"), index=True, nullable=False)
    user_id: Mapped[str] = mapped_column(String(36), nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    generated_sql: Mapped[str] = mapped_column(Text, default="", nullable=False)
    clarification_prompt: Mapped[str] = mapped_column(Text, default="", nullable=False)
    columns_json: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    rows_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    chart_spec_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    explanation: Mapped[str] = mapped_column(Text, default="", nullable=False)
    error_message: Mapped[str] = mapped_column(Text, default="", nullable=False)


# ---------------------------------------------------------------------------
# Theme 11: Multimodal Input Artifacts & Structured Intents
# ---------------------------------------------------------------------------
class MultimodalArtifact(Base, TenantScopedMixin):
    __tablename__ = "multimodal_artifacts"

    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), index=True, nullable=False)
    modality: Mapped[str] = mapped_column(String(32), nullable=False)
    filename: Mapped[str] = mapped_column(String(240), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(128), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    storage_path: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    extracted_text: Mapped[str] = mapped_column(Text, default="", nullable=False)
    structured_intent_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    uncertainty_notes: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    user_confirmed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    cloud_consent: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    linked_run_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
