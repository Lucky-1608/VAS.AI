"""Domain workspace routers covering Themes 4, 5, 6, 7, 8, 9, and 11."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, File, Form, Header, Request, UploadFile
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from vas_core.auth.security import ActorContext
from vas_core.db.base import get_db
from vas_core.db.models import (
    AnalyticsDataset,
    AnalyticsQueryRun,
    CalendarEvent,
    CodeReviewSession,
    MultimodalArtifact,
    ResearchSession,
)
from vas_core.db.repository import get_scoped_or_404
from vas_core.domains.automation import verify_webhook_signature
from vas_core.errors import ApprovalRequiredError, PolicyBlockedError

from apps.api.deps import ServiceContainer, get_current_actor, get_services

router = APIRouter(prefix="/api/v1", tags=["domains"])


# ===========================================================================
# Theme 7: Personal Workspace
# ===========================================================================
class MemoryCreateRequest(BaseModel):
    memory_type: str = Field(..., description="preference|goal|fact|progress|episodic")
    key: str = Field(..., min_length=1, max_length=120)
    content: str = Field(..., min_length=1, max_length=2000)
    user_confirmed: bool = True
    consent_granted: bool = True


class MemoryUpdateRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=2000)
    user_confirmed: bool = True


class PersonalPrefsRequest(BaseModel):
    proactive_enabled: bool | None = None
    memory_enabled: bool | None = None
    timezone_name: str | None = None
    quiet_hours_start: int | None = None
    quiet_hours_end: int | None = None


class TaskCreateRequest(BaseModel):
    title: str = Field(..., min_length=2, max_length=240)
    description: str = ""
    category: str = "study"
    priority: int = 2
    estimated_minutes: int = 45
    due_at: datetime | None = None


class TaskStatusRequest(BaseModel):
    status: str


class ReminderCreateRequest(BaseModel):
    title: str = Field(..., min_length=2, max_length=240)
    message: str = Field(..., min_length=2, max_length=1000)
    scheduled_for: datetime
    recurrence: str = "once"
    channel: str = "in_app"


@router.get("/personal/memories")
async def personal_list_memories(
    q: str | None = None,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
    svc: ServiceContainer = Depends(get_services),
) -> list[dict[str, Any]]:
    actor.require_permission("memory:read")
    rows = await svc.personal.list_memories(db, actor=actor, query=q)
    return [
        {
            "id": m.id,
            "memory_type": m.memory_type,
            "key": m.key,
            "content": m.content,
            "source": m.source,
            "provenance": m.provenance,
            "confidence": m.confidence,
            "user_confirmed": m.user_confirmed,
            "visibility": m.visibility,
            "updated_at": m.updated_at.isoformat(),
        }
        for m in rows
    ]


@router.post("/personal/memories")
async def personal_create_memory(
    body: MemoryCreateRequest,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
    svc: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    actor.require_permission("memory:write")
    m = await svc.personal.create_memory(
        db,
        actor=actor,
        memory_type=body.memory_type,
        key=body.key,
        content=body.content,
        user_confirmed=body.user_confirmed,
        consent_granted=body.consent_granted,
    )
    await db.commit()
    return {"id": m.id, "memory_type": m.memory_type, "key": m.key, "content": m.content}


@router.put("/personal/memories/{memory_id}")
async def personal_update_memory(
    memory_id: str,
    body: MemoryUpdateRequest,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
    svc: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    actor.require_permission("memory:write")
    m = await svc.personal.update_memory(db, actor=actor, memory_id=memory_id, content=body.content, user_confirmed=body.user_confirmed)
    await db.commit()
    return {"id": m.id, "content": m.content, "user_confirmed": m.user_confirmed}


@router.delete("/personal/memories/{memory_id}")
async def personal_delete_memory(
    memory_id: str,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
    svc: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    actor.require_permission("memory:write")
    res = await svc.personal.delete_memory(db, actor=actor, memory_id=memory_id)
    await db.commit()
    return res


@router.put("/personal/preferences")
async def personal_update_prefs(
    body: PersonalPrefsRequest,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
    svc: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    user = await svc.personal.update_preferences(
        db,
        actor=actor,
        proactive_enabled=body.proactive_enabled,
        memory_enabled=body.memory_enabled,
        timezone_name=body.timezone_name,
        quiet_hours_start=body.quiet_hours_start,
        quiet_hours_end=body.quiet_hours_end,
    )
    await db.commit()
    return {
        "proactive_enabled": user.proactive_enabled,
        "memory_enabled": user.memory_enabled,
        "timezone": user.timezone,
        "quiet_hours_start": user.quiet_hours_start,
        "quiet_hours_end": user.quiet_hours_end,
    }


@router.get("/personal/tasks")
async def personal_list_tasks(
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
    svc: ServiceContainer = Depends(get_services),
) -> list[dict[str, Any]]:
    rows = await svc.personal.list_tasks(db, actor=actor)
    return [
        {
            "id": t.id,
            "title": t.title,
            "description": t.description,
            "category": t.category,
            "priority": t.priority,
            "estimated_minutes": t.estimated_minutes,
            "status": t.status,
            "due_at": t.due_at.isoformat() if t.due_at else None,
        }
        for t in rows
    ]


@router.post("/personal/tasks")
async def personal_create_task(
    body: TaskCreateRequest,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
    svc: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    t = await svc.personal.create_task(
        db,
        actor=actor,
        title=body.title,
        description=body.description,
        category=body.category,
        priority=body.priority,
        estimated_minutes=body.estimated_minutes,
        due_at=body.due_at,
    )
    await db.commit()
    return {"id": t.id, "title": t.title, "status": t.status}


@router.patch("/personal/tasks/{task_id}")
async def personal_update_task(
    task_id: str,
    body: TaskStatusRequest,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
    svc: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    t = await svc.personal.update_task_status(db, actor=actor, task_id=task_id, status=body.status)
    await db.commit()
    return {"id": t.id, "title": t.title, "status": t.status}


@router.get("/personal/briefing")
async def personal_briefing(
    available_minutes: int = 180,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
    svc: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    res = await svc.personal.generate_adaptive_briefing(db, actor=actor, available_minutes=available_minutes)
    await db.commit()
    return res


@router.get("/personal/reminders")
async def personal_list_reminders(
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
    svc: ServiceContainer = Depends(get_services),
) -> list[dict[str, Any]]:
    rows = await svc.personal.list_reminders(db, actor=actor)
    return [
        {
            "id": r.id,
            "title": r.title,
            "message": r.message,
            "channel": r.channel,
            "timezone": r.timezone,
            "recurrence": r.recurrence,
            "scheduled_for": r.scheduled_for.isoformat(),
            "status": r.status,
            "delivery_status": r.delivery_status,
        }
        for r in rows
    ]


@router.post("/personal/reminders")
async def personal_create_reminder(
    body: ReminderCreateRequest,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
    svc: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    r = await svc.personal.schedule_reminder(
        db,
        actor=actor,
        title=body.title,
        message=body.message,
        scheduled_for=body.scheduled_for,
        recurrence=body.recurrence,
        channel=body.channel,
    )
    await db.commit()
    return {"id": r.id, "title": r.title, "status": r.status, "scheduled_for": r.scheduled_for.isoformat()}


@router.get("/personal/calendar")
async def personal_list_calendar(
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = list(
        (
            await db.execute(
                select(CalendarEvent)
                .where(CalendarEvent.tenant_id == actor.tenant_id, CalendarEvent.user_id == actor.user_id)
                .order_by(CalendarEvent.start_at.asc())
            )
        ).scalars().all()
    )
    return [
        {
            "id": e.id,
            "title": e.title,
            "description": e.description,
            "start_at": e.start_at.isoformat(),
            "end_at": e.end_at.isoformat(),
            "timezone": e.timezone,
            "source": e.source,
        }
        for e in rows
    ]


# ===========================================================================
# Theme 4: Research & Knowledge Lab
# ===========================================================================
class ResearchCreateRequest(BaseModel):
    question: str = Field(..., min_length=5, max_length=2000)
    audience: str = "developer"
    uploaded_artifact_ids: list[str] | None = None
    public_urls: list[str] | None = None


class ResearchFollowupRequest(BaseModel):
    question: str = Field(..., min_length=3, max_length=1000)


@router.get("/research/sessions")
async def research_list(
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = list(
        (
            await db.execute(
                select(ResearchSession).where(ResearchSession.tenant_id == actor.tenant_id).order_by(ResearchSession.created_at.desc()).limit(30)
            )
        ).scalars().all()
    )
    return [
        {
            "id": s.id,
            "question": s.question,
            "audience": s.audience,
            "status": s.status,
            "subquestions": s.subquestions_json,
            "report": s.report_json,
            "contradictions": s.contradictions_json,
            "open_questions": s.open_questions_json,
            "created_at": s.created_at.isoformat(),
        }
        for s in rows
    ]


@router.post("/research/sessions")
async def research_create(
    body: ResearchCreateRequest,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
    svc: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    session, _sources = await svc.research.create_session(
        db,
        actor=actor,
        question=body.question,
        audience=body.audience,
        uploaded_artifact_ids=body.uploaded_artifact_ids,
        public_urls=body.public_urls,
    )
    await db.commit()
    return {
        "id": session.id,
        "question": session.question,
        "status": session.status,
        "subquestions": session.subquestions_json,
        "report": session.report_json,
        "contradictions": session.contradictions_json,
        "open_questions": session.open_questions_json,
    }


@router.post("/research/sessions/{session_id}/followup")
async def research_followup(
    session_id: str,
    body: ResearchFollowupRequest,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
    svc: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    return await svc.research.ask_followup(db, actor=actor, session_id=session_id, followup_question=body.question)


@router.get("/research/sessions/{session_id}/export")
async def research_export(
    session_id: str,
    fmt: str = "markdown",
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
    svc: ServiceContainer = Depends(get_services),
) -> PlainTextResponse:
    session = await get_scoped_or_404(db, ResearchSession, tenant_id=actor.tenant_id, record_id=session_id)
    content = svc.research.export_report(session, fmt=fmt)
    media = "text/html" if fmt == "html" else "text/markdown"
    return PlainTextResponse(content, media_type=media)


# ===========================================================================
# Theme 5: Coding & DevOps Studio
# ===========================================================================
class CodeReviewRequest(BaseModel):
    repo_name: str = Field(..., min_length=2, max_length=180)
    commit_sha: str = Field(..., min_length=6, max_length=64)
    pr_title: str = Field(default="PR Security & Bug Review", max_length=240)
    files: dict[str, str]
    ci_log_text: str = ""


class PatchApplyRequest(BaseModel):
    expected_base_sha: str
    target_branch: str
    approval_id: str | None = None


@router.get("/developer/reviews")
async def developer_list_reviews(
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = list(
        (
            await db.execute(
                select(CodeReviewSession).where(CodeReviewSession.tenant_id == actor.tenant_id).order_by(CodeReviewSession.created_at.desc()).limit(30)
            )
        ).scalars().all()
    )
    return [
        {
            "id": r.id,
            "repo_name": r.repo_name,
            "commit_sha": r.commit_sha,
            "pr_title": r.pr_title,
            "status": r.status,
            "findings": r.findings_json,
            "suggested_tests": r.suggested_tests_json,
            "proposed_patch": r.proposed_patch,
            "patch_approval_id": r.patch_approval_id,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


@router.post("/developer/reviews")
async def developer_create_review(
    body: CodeReviewRequest,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
    svc: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    session = await svc.developer.review_snapshot(
        db,
        actor=actor,
        repo_name=body.repo_name,
        commit_sha=body.commit_sha,
        pr_title=body.pr_title,
        files=body.files,
        ci_log_text=body.ci_log_text,
    )
    await db.commit()
    return {
        "id": session.id,
        "repo_name": session.repo_name,
        "commit_sha": session.commit_sha,
        "pr_title": session.pr_title,
        "status": session.status,
        "findings": session.findings_json,
        "suggested_tests": session.suggested_tests_json,
        "proposed_patch": session.proposed_patch,
        "auto_merged": False,
        "auto_executed": False,
    }


@router.post("/developer/reviews/{session_id}/patch")
async def developer_request_patch(
    session_id: str,
    body: PatchApplyRequest,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
    svc: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    try:
        res = await svc.developer.request_or_apply_patch(
            db,
            actor=actor,
            session_id=session_id,
            expected_base_sha=body.expected_base_sha,
            target_branch=body.target_branch,
            approval_id=body.approval_id,
        )
    except (ApprovalRequiredError, PolicyBlockedError):
        await db.commit()
        raise
    await db.commit()
    return res


# ===========================================================================
# Theme 6: Workflow & Business Automation Studio
# ===========================================================================
class WorkflowEnquiryRequest(BaseModel):
    workflow_slug: str = "agency-client-onboarding"
    idempotency_key: str = Field(..., min_length=4, max_length=128)
    client_name: str = ""
    client_email: str = ""
    company: str = ""
    project_scope: str = ""
    budget_usd: int | None = None
    message: str = ""


class WorkflowDecideRequest(BaseModel):
    approve: bool
    reason: str = ""


@router.get("/automation/dashboard")
async def automation_dashboard(
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
    svc: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    return await svc.automation.get_dashboard(db, tenant_id=actor.tenant_id)


@router.post("/automation/enquiries")
async def automation_submit_enquiry(
    body: WorkflowEnquiryRequest,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
    svc: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    run = await svc.automation.submit_enquiry(
        db,
        actor=actor,
        workflow_slug=body.workflow_slug,
        idempotency_key=body.idempotency_key,
        payload=body.model_dump(),
    )
    await db.commit()
    return {
        "id": run.id,
        "status": run.status,
        "idempotency_key": run.idempotency_key,
        "extracted": run.extracted_json,
        "decision_reason": run.decision_reason,
        "escalation_reason": run.escalation_reason,
        "approval_id": run.approval_id,
        "crm_record_id": run.crm_record_id,
        "trace": run.trace_json,
    }


@router.post("/automation/webhooks/onboarding")
async def automation_signed_webhook(
    request: Request,
    x_vas_timestamp: str = Header(...),
    x_vas_signature: str = Header(...),
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
    svc: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    raw_body = await request.body()
    verify_webhook_signature(raw_body, x_vas_timestamp, x_vas_signature)
    data = await request.json()
    idem = str(data.get("idempotency_key") or f"wh-{x_vas_timestamp}")
    run = await svc.automation.submit_enquiry(
        db,
        actor=actor,
        workflow_slug=str(data.get("workflow_slug") or "agency-client-onboarding"),
        idempotency_key=idem,
        payload=data,
    )
    await db.commit()
    return {"id": run.id, "status": run.status, "approval_id": run.approval_id, "crm_record_id": run.crm_record_id}


@router.post("/automation/runs/{run_id}/decide")
async def automation_decide(
    run_id: str,
    body: WorkflowDecideRequest,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
    svc: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    run = await svc.automation.decide_onboarding(
        db, actor=actor, workflow_run_id=run_id, approve=body.approve, reason=body.reason
    )
    await db.commit()
    return {"id": run.id, "status": run.status, "decision_reason": run.decision_reason, "crm_record_id": run.crm_record_id}


class InvoiceProcessRequest(BaseModel):
    idempotency_key: str = Field(..., min_length=4, max_length=128)
    raw_text: str = Field(..., min_length=10, max_length=8000)
    authorized_po_limit_usd: float = Field(default=10000.0, gt=0)


@router.post("/automation/invoices")
async def automation_process_invoice(
    body: InvoiceProcessRequest,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
    svc: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    res = await svc.automation.process_invoice_document(
        db,
        actor=actor,
        idempotency_key=body.idempotency_key,
        raw_text=body.raw_text,
        authorized_po_limit_usd=body.authorized_po_limit_usd,
    )
    await db.commit()
    return res


# ===========================================================================
# Theme 9: Read-Only Analytics Studio
# ===========================================================================
class AnalyticsQueryRequest(BaseModel):
    dataset_id: str
    question: str = Field(..., min_length=2, max_length=1000)
    explicit_sql: str | None = None


@router.get("/analytics/datasets")
async def analytics_list_datasets(
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = list(
        (
            await db.execute(
                select(AnalyticsDataset).where(AnalyticsDataset.tenant_id == actor.tenant_id).order_by(AnalyticsDataset.created_at.desc())
            )
        ).scalars().all()
    )
    return [
        {
            "id": d.id,
            "name": d.name,
            "table_name": d.table_name,
            "version": d.version,
            "content_hash": d.content_hash,
            "row_count": d.row_count,
            "columns": d.columns_json,
            "profile": d.profile_json,
        }
        for d in rows
    ]


@router.post("/analytics/datasets/upload")
async def analytics_upload_csv(
    name: str = Form(...),
    file: UploadFile = File(...),
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
    svc: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    raw = await file.read()
    ds = await svc.analytics.upload_csv(
        db, actor=actor, name=name, filename=file.filename or "upload.csv", content_bytes=raw
    )
    await db.commit()
    return {
        "id": ds.id,
        "name": ds.name,
        "table_name": ds.table_name,
        "row_count": ds.row_count,
        "columns": ds.columns_json,
        "profile": ds.profile_json,
    }


@router.post("/analytics/query")
async def analytics_run_query(
    body: AnalyticsQueryRequest,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
    svc: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    run = await svc.analytics.run_query(
        db, actor=actor, dataset_id=body.dataset_id, question=body.question, explicit_sql=body.explicit_sql
    )
    await db.commit()
    return {
        "id": run.id,
        "dataset_id": run.dataset_id,
        "question": run.question,
        "status": run.status,
        "generated_sql": run.generated_sql,
        "clarification_prompt": run.clarification_prompt,
        "columns": run.columns_json,
        "rows": run.rows_json,
        "chart_spec": run.chart_spec_json,
        "explanation": run.explanation,
    }


@router.get("/analytics/runs/{run_id}/export.csv")
async def analytics_export_csv(
    run_id: str,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
    svc: ServiceContainer = Depends(get_services),
) -> PlainTextResponse:
    run = await get_scoped_or_404(db, AnalyticsQueryRun, tenant_id=actor.tenant_id, record_id=run_id)
    return PlainTextResponse(svc.analytics.export_safe_csv(run), media_type="text/csv")


@router.get("/analytics/datasets/{dataset_id}/anomalies")
async def analytics_detect_anomalies(
    dataset_id: str,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
    svc: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    ds = await get_scoped_or_404(db, AnalyticsDataset, tenant_id=actor.tenant_id, record_id=dataset_id)
    return svc.analytics.detect_anomalies(ds)


# ===========================================================================
# Theme 11: Multimodal Center
# ===========================================================================
class ConfirmIntentRequest(BaseModel):
    corrected_intent: dict[str, Any]


@router.get("/multimodal/artifacts")
async def multimodal_list(
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = list(
        (
            await db.execute(
                select(MultimodalArtifact)
                .where(MultimodalArtifact.tenant_id == actor.tenant_id, MultimodalArtifact.user_id == actor.user_id)
                .order_by(MultimodalArtifact.created_at.desc())
                .limit(30)
            )
        ).scalars().all()
    )
    return [
        {
            "id": a.id,
            "modality": a.modality,
            "filename": a.filename,
            "mime_type": a.mime_type,
            "size_bytes": a.size_bytes,
            "content_hash": a.content_hash,
            "extracted_text": a.extracted_text[:2000],
            "structured_intent": a.structured_intent_json,
            "uncertainty_notes": a.uncertainty_notes,
            "user_confirmed": a.user_confirmed,
            "created_at": a.created_at.isoformat(),
        }
        for a in rows
    ]


@router.post("/multimodal/upload")
async def multimodal_upload(
    file: UploadFile = File(...),
    transcript_override: str = Form(default=""),
    cloud_consent: bool = Form(default=False),
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
    svc: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    raw = await file.read()
    mm = await svc.multimodal.ingest_upload(
        db,
        actor=actor,
        filename=file.filename or "upload.txt",
        mime_type=file.content_type or "text/plain",
        content_bytes=raw,
        transcript_override=transcript_override,
        cloud_consent=cloud_consent,
    )
    await db.commit()
    return {
        "id": mm.id,
        "modality": mm.modality,
        "filename": mm.filename,
        "mime_type": mm.mime_type,
        "content_hash": mm.content_hash,
        "extracted_text": mm.extracted_text[:2000],
        "structured_intent": mm.structured_intent_json,
        "uncertainty_notes": mm.uncertainty_notes,
        "user_confirmed": mm.user_confirmed,
    }


@router.post("/multimodal/artifacts/{artifact_id}/confirm")
async def multimodal_confirm(
    artifact_id: str,
    body: ConfirmIntentRequest,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
    svc: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    res = await svc.multimodal.confirm_and_execute(
        db, actor=actor, artifact_id=artifact_id, corrected_intent=body.corrected_intent
    )
    await db.commit()
    return res


@router.delete("/multimodal/artifacts/{artifact_id}")
async def multimodal_delete(
    artifact_id: str,
    actor: ActorContext = Depends(get_current_actor),
    db: AsyncSession = Depends(get_db),
    svc: ServiceContainer = Depends(get_services),
) -> dict[str, Any]:
    res = await svc.multimodal.delete_artifact(db, actor=actor, artifact_id=artifact_id)
    await db.commit()
    return res
