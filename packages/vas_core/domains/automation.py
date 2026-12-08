"""Theme 6: Workflow & Business Automation Studio (Agency Client Enquiry & Onboarding)."""

from __future__ import annotations

import hashlib
import hmac
import re
import time
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from vas_core.auth.security import ActorContext
from vas_core.config import get_settings
from vas_core.db.models import CrmRecord, WorkflowDefinition, WorkflowRun
from vas_core.db.repository import get_scoped_or_404
from vas_core.errors import ConflictError, ForbiddenError, PolicyBlockedError, VasError
from vas_core.security.approvals import ApprovalService
from vas_core.security.policy import ActionContext, PolicyEngine

ALLOWLISTED_STEP_TYPES = {
    "structured_extract",
    "deterministic_validate",
    "crm_lookup",
    "draft_onboarding",
    "manager_approval",
    "escalate_human",
}

PROHIBITED_AUTONOMOUS_TERMS = re.compile(
    r"(?i)\b(?:wire\s+transfer|sign\s+contract\s+automatically|auto[- ]?charge|approve\s+payment)\b"
)


def verify_webhook_signature(body_bytes: bytes, timestamp_header: str, signature_header: str) -> None:
    """Validate HMAC-SHA256 webhook signature and 5-minute replay window."""
    try:
        ts = int(timestamp_header)
    except ValueError as exc:
        raise PolicyBlockedError("Invalid webhook timestamp header") from exc

    if abs(int(time.time()) - ts) > 300:
        raise PolicyBlockedError("Webhook timestamp outside 300s replay window")

    secret = get_settings().webhook_signing_secret.encode("utf-8")
    expected = hmac.new(secret, f"{ts}.".encode("utf-8") + body_bytes, hashlib.sha256).hexdigest()
    provided = signature_header.removeprefix("sha256=").strip()
    if not hmac.compare_digest(expected, provided):
        raise PolicyBlockedError("Invalid webhook HMAC signature")


class AutomationStudioService:
    """Versioned agency onboarding workflows with idempotency, manager approvals, and escalations."""

    def __init__(self, *, policy: PolicyEngine, approvals: ApprovalService) -> None:
        self.policy = policy
        self.approvals = approvals

    async def publish_definition(
        self,
        db: AsyncSession,
        *,
        actor: ActorContext,
        slug: str,
        name: str,
        trigger_type: str,
        steps: list[dict[str, Any]],
    ) -> WorkflowDefinition:
        if actor.role != "admin":
            raise ForbiddenError("Only tenant admins may publish workflow definitions.")
        if not steps:
            raise VasError("invalid_workflow", "Workflow definition must have at least one step.")
        seen_ids: set[str] = set()
        for step in steps:
            stype = step.get("type", "")
            sid = step.get("id", "")
            if stype not in ALLOWLISTED_STEP_TYPES:
                raise PolicyBlockedError(f"Step type '{stype}' is not allowlisted (arbitrary code forbidden).")
            if not sid or sid in seen_ids:
                raise VasError("invalid_workflow", f"Duplicate or missing step id '{sid}'.")
            seen_ids.add(sid)

        existing = (
            await db.execute(
                select(WorkflowDefinition)
                .where(WorkflowDefinition.tenant_id == actor.tenant_id, WorkflowDefinition.slug == slug)
                .order_by(WorkflowDefinition.version.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        next_version = (existing.version + 1) if existing else 1

        wf = WorkflowDefinition(
            tenant_id=actor.tenant_id,
            slug=slug.strip(),
            name=name.strip(),
            version=next_version,
            trigger_type=trigger_type,
            steps_json=steps,
            published=True,
            created_by=actor.user_id,
        )
        db.add(wf)
        await db.flush()
        return wf

    async def submit_enquiry(
        self,
        db: AsyncSession,
        *,
        actor: ActorContext,
        workflow_slug: str,
        idempotency_key: str,
        payload: dict[str, Any],
    ) -> WorkflowRun:
        actor.require_permission("automation:submit")

        # Strict idempotency check prevents duplicate CRM projects from replayed webhooks
        existing_run = (
            await db.execute(
                select(WorkflowRun).where(
                    WorkflowRun.tenant_id == actor.tenant_id,
                    WorkflowRun.idempotency_key == idempotency_key,
                )
            )
        ).scalar_one_or_none()
        if existing_run is not None:
            return existing_run

        wf = (
            await db.execute(
                select(WorkflowDefinition)
                .where(
                    WorkflowDefinition.tenant_id == actor.tenant_id,
                    WorkflowDefinition.slug == workflow_slug,
                    WorkflowDefinition.published.is_(True),
                )
                .order_by(WorkflowDefinition.version.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if wf is None:
            raise VasError("workflow_not_found", f"Published workflow '{workflow_slug}' not found", status_code=404)

        trace: list[dict[str, Any]] = []

        # Step 1: Structured extraction from enquiry fields/message
        raw_message = str(payload.get("message", ""))
        email_match = re.search(r"[\w.\-+]+@[\w.\-]+\.\w+", raw_message)
        budget_match = re.search(r"\$?(\d{3,7})", raw_message)

        client_name = str(payload.get("client_name") or "").strip()
        client_email = str(payload.get("client_email") or (email_match.group(0) if email_match else "")).strip()
        company = str(payload.get("company") or "Independent Client").strip()
        project_scope = str(payload.get("project_scope") or raw_message).strip()
        budget_usd = payload.get("budget_usd")
        if budget_usd is None and budget_match:
            budget_usd = int(budget_match.group(1))

        classification = (
            "ai_agent_build"
            if any(k in project_scope.lower() for k in ["agent", "ai", "llm", "automation", "rag"])
            else "web_platform"
        )
        extracted = {
            "client_name": client_name,
            "client_email": client_email,
            "company": company,
            "project_scope": project_scope[:500],
            "budget_usd": budget_usd,
            "classification": classification,
        }
        trace.append({"step": "extract", "status": "done", "output": extracted})

        # Step 2: Deterministic business validation & escalation rules
        missing: list[str] = []
        if not client_name:
            missing.append("client_name")
        if not client_email or "@" not in client_email:
            missing.append("client_email")
        if len(project_scope) < 15:
            missing.append("project_scope (too brief/ambiguous)")

        prohibited = bool(PROHIBITED_AUTONOMOUS_TERMS.search(project_scope))
        if missing or prohibited:
            reason = (
                "Enquiry requests prohibited autonomous contractual/payment action; routed to human."
                if prohibited
                else f"Missing or ambiguous required fields: {', '.join(missing)}"
            )
            trace.append({"step": "validate", "status": "escalated", "reason": reason})
            run = WorkflowRun(
                tenant_id=actor.tenant_id,
                definition_id=wf.id,
                submitted_by=actor.user_id,
                idempotency_key=idempotency_key,
                status="escalated",
                input_json=payload,
                extracted_json=extracted,
                decision_reason="Deterministic validation escalated enquiry to human operator.",
                escalation_reason=reason,
                trace_json=trace,
            )
            db.add(run)
            await db.flush()
            return run

        trace.append({"step": "validate", "status": "done", "reason": "All required fields validated."})

        # Step 3: Check existing CRM records in tenant
        existing_crm = (
            await db.execute(
                select(CrmRecord).where(
                    CrmRecord.tenant_id == actor.tenant_id,
                    CrmRecord.client_email == client_email,
                )
            )
        ).scalar_one_or_none()
        trace.append({"step": "dedup", "status": "done", "existing_client": existing_crm is not None})

        # Step 4: Create internal DRAFT CRM record + draft plan + draft email (not sent!)
        budget_band = (
            "enterprise" if (budget_usd and int(budget_usd) >= 25000) else ("growth" if (budget_usd and int(budget_usd) >= 8000) else "starter")
        )
        draft_plan = [
            f"Discovery & architecture workshop for {company} ({classification})",
            "Scope & milestone sign-off (requires human partner review)",
            "Sprint 1 prototype delivery & security review",
        ]
        draft_email = (
            f"Subject: [DRAFT — NOT SENT] Welcome to VAS Services, {client_name}\n\n"
            f"Thank you for reaching out regarding {project_scope[:160]}. "
            "Our team is reviewing your scope and will follow up after internal onboarding approval."
        )
        crm = CrmRecord(
            tenant_id=actor.tenant_id,
            client_name=client_name,
            client_email=client_email,
            company=company,
            project_scope=project_scope[:500],
            budget_band=budget_band,
            classification=classification,
            status="draft",
            draft_plan_json=draft_plan,
            draft_email_text=draft_email,
        )
        db.add(crm)
        await db.flush()
        trace.append({"step": "draft", "status": "done", "crm_record_id": crm.id})

        # Step 5: Create single-use Manager Approval request before activating CRM record
        action_ctx = ActionContext(
            actor=actor,
            tool_name="automation_finalize_onboarding",
            tool_version="1.0.0",
            action_type="write_internal",
            side_effect_level="reversible_internal",
            required_permission="automation:submit",
            arguments={"crm_record_id": crm.id, "client_email": client_email, "budget_band": budget_band},
            target=f"crm:{crm.id}",
            destination="local_crm",
            data_sensitivity="sensitive",
            is_registered_tool=True,
        )
        decision = self.policy.evaluate(action_ctx)
        approval = await self.approvals.create_request(
            db,
            actor=actor,
            decision=decision,
            tool_name=action_ctx.tool_name,
            tool_version=action_ctx.tool_version,
            target=action_ctx.target,
            destination=action_ctx.destination,
            preview_text=f"Finalize CRM onboarding record for {client_name} ({company}, band={budget_band}). External email remains a draft.",
        )
        trace.append({"step": "approve", "status": "awaiting_approval", "approval_id": approval.id})

        run = WorkflowRun(
            tenant_id=actor.tenant_id,
            definition_id=wf.id,
            submitted_by=actor.user_id,
            idempotency_key=idempotency_key,
            status="awaiting_approval",
            input_json=payload,
            extracted_json=extracted,
            decision_reason="Draft onboarding created; awaiting manager approval to finalize CRM record.",
            approval_id=approval.id,
            crm_record_id=crm.id,
            trace_json=trace,
        )
        db.add(run)
        await db.flush()
        return run

    async def decide_onboarding(
        self,
        db: AsyncSession,
        *,
        actor: ActorContext,
        workflow_run_id: str,
        approve: bool,
        reason: str = "",
    ) -> WorkflowRun:
        actor.require_permission("automation:approve")
        run = await get_scoped_or_404(db, WorkflowRun, tenant_id=actor.tenant_id, record_id=workflow_run_id)
        if run.status != "awaiting_approval" or not run.approval_id or not run.crm_record_id:
            raise ConflictError(f"WorkflowRun is not awaiting approval (status={run.status})")

        crm = await get_scoped_or_404(db, CrmRecord, tenant_id=actor.tenant_id, record_id=run.crm_record_id)
        await self.approvals.decide(db, actor=actor, approval_id=run.approval_id, approve=approve, reason=reason)

        if not approve:
            run.status = "rejected"
            run.decision_reason = f"Rejected by manager ({actor.email}): {reason or 'No reason provided'}"
            crm.status = "rejected_draft"
            run.trace_json = list(run.trace_json) + [{"step": "approve", "status": "rejected", "by": actor.email}]
            await db.flush()
            return run

        # Re-evaluate and consume single-use approval atomically
        submitter_ctx = ActorContext(
            user_id=run.submitted_by,
            tenant_id=actor.tenant_id,
            email=actor.email,
            role="manager",
        )
        action_ctx = ActionContext(
            actor=submitter_ctx,
            tool_name="automation_finalize_onboarding",
            tool_version="1.0.0",
            action_type="write_internal",
            side_effect_level="reversible_internal",
            required_permission="automation:submit",
            arguments={"crm_record_id": crm.id, "client_email": crm.client_email, "budget_band": crm.budget_band},
            target=f"crm:{crm.id}",
            destination="local_crm",
            data_sensitivity="sensitive",
            is_registered_tool=True,
        )
        decision = self.policy.evaluate(action_ctx)
        await self.approvals.consume_for_execution(
            db,
            actor=actor,
            approval_id=run.approval_id,
            expected_decision=decision,
        )
        crm.status = "active"
        run.status = "processed"
        run.decision_reason = f"Approved by manager ({actor.email}) and finalized in CRM."
        run.trace_json = list(run.trace_json) + [{"step": "approve", "status": "approved_and_finalized", "by": actor.email}]
        await db.flush()
        return run

    async def get_dashboard(self, db: AsyncSession, *, tenant_id: str) -> dict[str, Any]:
        runs = list(
            (
                await db.execute(
                    select(WorkflowRun).where(WorkflowRun.tenant_id == tenant_id).order_by(WorkflowRun.created_at.desc())
                )
            ).scalars().all()
        )
        defs = list(
            (
                await db.execute(
                    select(WorkflowDefinition).where(WorkflowDefinition.tenant_id == tenant_id).order_by(WorkflowDefinition.version.desc())
                )
            ).scalars().all()
        )
        counts = {
            "processed": sum(1 for r in runs if r.status == "processed"),
            "awaiting_approval": sum(1 for r in runs if r.status == "awaiting_approval"),
            "escalated": sum(1 for r in runs if r.status == "escalated"),
            "rejected": sum(1 for r in runs if r.status == "rejected"),
            "failed": sum(1 for r in runs if r.status == "failed"),
            "total": len(runs),
        }
        return {
            "counts": counts,
            "definitions": [
                {
                    "id": d.id,
                    "slug": d.slug,
                    "name": d.name,
                    "version": d.version,
                    "trigger_type": d.trigger_type,
                    "steps": d.steps_json,
                }
                for d in defs
            ],
            "runs": [
                {
                    "id": r.id,
                    "idempotency_key": r.idempotency_key,
                    "status": r.status,
                    "extracted": r.extracted_json,
                    "decision_reason": r.decision_reason,
                    "escalation_reason": r.escalation_reason,
                    "approval_id": r.approval_id,
                    "crm_record_id": r.crm_record_id,
                    "trace": r.trace_json,
                    "created_at": r.created_at.isoformat(),
                }
                for r in runs[:50]
            ],
        }

    async def process_invoice_document(
        self,
        db: AsyncSession,
        *,
        actor: ActorContext,
        idempotency_key: str,
        raw_text: str,
        authorized_po_limit_usd: float = 10000.0,
    ) -> dict[str, Any]:
        """Demo 3: Extract invoice fields, detect discrepancies, and route to manager approval (never auto-pays)."""
        actor.require_permission("automation:submit")

        vendor_m = re.search(r"(?i)vendor\s*[:\-]\s*([^\n,;]+)", raw_text)
        inv_m = re.search(r"(?i)invoice(?:\s*#|\s*no\.?|\s*id)?\s*[:\-]?\s*([A-Z0-9\-]{3,24})", raw_text)
        amt_m = re.search(r"\$\s*([0-9,]+(?:\.[0-9]{2})?)", raw_text)
        due_m = re.search(r"(20\d{2}-\d{2}-\d{2})", raw_text)

        vendor = vendor_m.group(1).strip() if vendor_m else ""
        invoice_number = inv_m.group(1).strip() if inv_m else ""
        amount_usd = float(amt_m.group(1).replace(",", "")) if amt_m else None
        due_date = due_m.group(1) if due_m else ""

        extracted = {
            "vendor": vendor,
            "invoice_number": invoice_number,
            "amount_usd": amount_usd,
            "due_date": due_date,
            "authorized_po_limit_usd": authorized_po_limit_usd,
        }
        discrepancies: list[str] = []
        if not vendor:
            discrepancies.append("Missing vendor name")
        if not invoice_number:
            discrepancies.append("Missing invoice number")
        if amount_usd is None:
            discrepancies.append("Missing invoice amount")
        elif amount_usd > authorized_po_limit_usd:
            discrepancies.append(
                f"Invoice amount ${amount_usd:,.2f} exceeds authorized PO limit ${authorized_po_limit_usd:,.2f}"
            )

        wf = (
            await db.execute(
                select(WorkflowDefinition)
                .where(WorkflowDefinition.tenant_id == actor.tenant_id)
                .order_by(WorkflowDefinition.version.desc())
                .limit(1)
            )
        ).scalar_one_or_none()

        status = "escalated" if discrepancies else "awaiting_approval"
        approval_id: str | None = None

        action_ctx = ActionContext(
            actor=actor,
            tool_name="automation_invoice_review",
            tool_version="1.0.0",
            action_type="write_internal",
            side_effect_level="reversible_internal",
            required_permission="automation:submit",
            arguments={
                "invoice_number": invoice_number or "missing",
                "vendor": vendor or "missing",
                "amount_usd": amount_usd or 0.0,
            },
            target=f"invoice:{invoice_number or 'unknown'}",
            destination="ap_manager_queue",
            data_sensitivity="sensitive",
            is_registered_tool=True,
            model_suggested_risk="high",
        )
        decision = self.policy.evaluate(action_ctx)
        approval = await self.approvals.create_request(
            db,
            actor=actor,
            decision=decision,
            tool_name=action_ctx.tool_name,
            tool_version=action_ctx.tool_version,
            target=action_ctx.target,
            destination=action_ctx.destination,
            preview_text=(
                f"Manager review required for invoice {invoice_number or 'N/A'} from {vendor or 'Unknown'} "
                f"(${amount_usd or 0:,.2f}). Discrepancies: {discrepancies or ['None']}. Payments are NEVER auto-executed."
            ),
        )
        approval_id = approval.id

        decision_reason = (
            f"Discrepancies flagged ({'; '.join(discrepancies)}); escalated to manager approval."
            if discrepancies
            else f"Invoice {invoice_number} validated within PO cap; awaiting explicit manager approval (no auto-payment)."
        )

        run_id = None
        if wf is not None:
            run = WorkflowRun(
                tenant_id=actor.tenant_id,
                definition_id=wf.id,
                submitted_by=actor.user_id,
                idempotency_key=idempotency_key,
                status=status,
                input_json={"raw_text": raw_text[:2000]},
                extracted_json=extracted,
                decision_reason=decision_reason,
                escalation_reason="; ".join(discrepancies),
                approval_id=approval_id,
                trace_json=[
                    {"step": "extract_invoice", "status": "done", "output": extracted},
                    {"step": "validate_po", "status": status, "discrepancies": discrepancies},
                    {"step": "manager_approval", "status": "awaiting_approval", "approval_id": approval_id},
                ],
            )
            db.add(run)
            await db.flush()
            run_id = run.id

        return {
            "id": run_id,
            "status": status,
            "extracted": extracted,
            "discrepancies": discrepancies,
            "decision_reason": decision_reason,
            "approval_id": approval_id,
            "auto_paid": False,
        }
