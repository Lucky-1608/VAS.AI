"""Durable single-use approval workflow and tamper-evident evidence receipts (Theme 10)."""

from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from vas_core.auth.security import ActorContext
from vas_core.config import utc_now
from vas_core.db.models import ApprovalRequest, EvidenceReceipt, Tenant
from vas_core.errors import ConflictError, ForbiddenError, NotFoundError, PolicyBlockedError
from vas_core.logging import redact_obj
from vas_core.security.policy import PolicyDecision, canonical_json

ROLE_RANK = {"guest": 0, "member": 1, "manager": 2, "admin": 3}


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class ApprovalService:
    """Manages durable, payload-hash-bound, single-use approvals and evidence receipts."""

    async def create_request(
        self,
        db: AsyncSession,
        *,
        actor: ActorContext,
        decision: PolicyDecision,
        tool_name: str,
        tool_version: str,
        target: str,
        destination: str,
        preview_text: str,
        run_id: str | None = None,
        step_id: str | None = None,
        ttl_minutes: int = 30,
    ) -> ApprovalRequest:
        if decision.forbidden:
            raise PolicyBlockedError(decision.reason)

        req = ApprovalRequest(
            tenant_id=actor.tenant_id,
            run_id=run_id,
            step_id=step_id,
            requester_id=actor.user_id,
            tool_name=tool_name,
            tool_version=tool_version,
            policy_version=decision.policy_version,
            risk_level=decision.risk_level,
            target=target,
            destination=destination,
            canonical_payload_json=decision.canonical_payload,
            action_hash=decision.action_hash,
            preview_text=preview_text,
            required_role=decision.required_role,
            status="pending",
            expires_at=utc_now() + timedelta(minutes=ttl_minutes),
        )
        db.add(req)
        await db.flush()
        return req

    async def decide(
        self,
        db: AsyncSession,
        *,
        actor: ActorContext,
        approval_id: str,
        approve: bool,
        reason: str = "",
    ) -> ApprovalRequest:
        stmt = select(ApprovalRequest).where(
            ApprovalRequest.tenant_id == actor.tenant_id,
            ApprovalRequest.id == approval_id,
        )
        res = await db.execute(stmt)
        req = res.scalar_one_or_none()
        if req is None:
            raise NotFoundError("Approval request not found")

        if req.status != "pending":
            raise ConflictError(f"Approval request is already '{req.status}' and cannot be modified")

        now = utc_now()
        if _ensure_utc(req.expires_at) <= now:
            req.status = "expired"
            await db.flush()
            raise ConflictError("Approval request has expired")

        # Role & cross-user checks
        actor_rank = ROLE_RANK.get(actor.role, -1)
        required_rank = ROLE_RANK.get(req.required_role, 4)
        if actor_rank < required_rank:
            raise ForbiddenError(
                f"Role '{actor.role}' cannot decide approval requiring '{req.required_role}'."
            )
        if actor.role == "guest":
            tenant = await db.get(Tenant, actor.tenant_id)
            if (not actor.is_guest or tenant is None or not tenant.is_demo
                    or req.tool_name != "task_mutate" or req.risk_level != "medium"
                    or req.requester_id != actor.user_id):
                raise ForbiddenError("Guests may only review their own sandbox checklist tasks.")
        if actor.role == "member" and req.requester_id != actor.user_id:
            raise ForbiddenError("Members may only approve their own medium-risk actions; managers/admins required otherwise.")

        decided = await db.execute(
            update(ApprovalRequest)
            .where(ApprovalRequest.id == req.id, ApprovalRequest.tenant_id == actor.tenant_id,
                   ApprovalRequest.status == "pending", ApprovalRequest.expires_at > now)
            .values(status="approved" if approve else "rejected", decided_by=actor.user_id,
                    decision_reason=reason, decided_at=now)
            .execution_options(synchronize_session=False)
        )
        if decided.rowcount != 1:
            raise ConflictError("Approval was already decided or expired")
        await db.refresh(req)
        return req

    async def consume_for_execution(
        self,
        db: AsyncSession,
        *,
        actor: ActorContext,
        approval_id: str,
        expected_decision: PolicyDecision,
    ) -> ApprovalRequest:
        """Atomically validate and consume a single-use approval immediately before execution."""
        if expected_decision.forbidden:
            raise PolicyBlockedError(f"Action is forbidden even with approval: {expected_decision.reason}")

        stmt = select(ApprovalRequest).where(
            ApprovalRequest.tenant_id == actor.tenant_id,
            ApprovalRequest.id == approval_id,
        )
        res = await db.execute(stmt)
        req = res.scalar_one_or_none()
        if req is None:
            raise PolicyBlockedError("Approval not found in actor tenant")

        if req.status == "consumed":
            raise PolicyBlockedError("Approval replay blocked: approval already consumed")
        if req.status != "approved":
            raise PolicyBlockedError(f"Approval is not approved (status={req.status})")

        now = utc_now()
        if _ensure_utc(req.expires_at) <= now:
            req.status = "expired"
            await db.flush()
            raise PolicyBlockedError("Approval expired prior to execution")

        if req.requester_id != actor.user_id and actor.role not in {"manager", "admin"}:
            raise PolicyBlockedError("Approval actor mismatch")

        if req.action_hash != expected_decision.action_hash:
            raise PolicyBlockedError("Approval invalidated: action arguments, target, or policy version changed")

        if req.policy_version != expected_decision.policy_version:
            raise PolicyBlockedError("Approval invalidated: policy version changed")

        consumed = await db.execute(
            update(ApprovalRequest)
            .where(ApprovalRequest.id == req.id, ApprovalRequest.tenant_id == actor.tenant_id,
                   ApprovalRequest.status == "approved", ApprovalRequest.expires_at > now,
                   ApprovalRequest.action_hash == expected_decision.action_hash,
                   ApprovalRequest.policy_version == expected_decision.policy_version)
            .values(status="consumed", consumed_at=now)
            .execution_options(synchronize_session=False)
        )
        if consumed.rowcount != 1:
            raise PolicyBlockedError("Approval was consumed, expired, or changed before execution")
        await db.refresh(req)
        return req

    async def invalidate_for_run(self, db: AsyncSession, *, tenant_id: str, run_id: str) -> int:
        stmt = select(ApprovalRequest).where(
            ApprovalRequest.tenant_id == tenant_id,
            ApprovalRequest.run_id == run_id,
            ApprovalRequest.status.in_(["pending", "approved"]),
        )
        res = await db.execute(stmt)
        rows = list(res.scalars().all())
        for row in rows:
            row.status = "canceled"
        await db.flush()
        return len(rows)

    async def record_evidence(
        self,
        db: AsyncSession,
        *,
        tenant_id: str,
        action_hash: str,
        outcome: str,
        verification_method: str,
        observed_evidence: dict[str, Any],
        run_id: str | None = None,
        step_id: str | None = None,
        tool_invocation_id: str | None = None,
        approval_id: str | None = None,
    ) -> EvidenceReceipt:
        # Serialize appends for a tenant on PostgreSQL. The effect and receipt
        # share the caller's transaction; SQLite serializes its writes itself.
        await db.execute(select(Tenant.id).where(Tenant.id == tenant_id).with_for_update())
        # Resolve the true chain tail deterministically even when multiple receipts
        # share the same millisecond timestamp (e.g., Windows / SQLite fast bursts).
        existing_stmt = (
            select(EvidenceReceipt.prev_hash, EvidenceReceipt.receipt_hash)
            .where(EvidenceReceipt.tenant_id == tenant_id)
            .order_by(EvidenceReceipt.created_at.desc())
        )
        existing_rows = list((await db.execute(existing_stmt)).all())
        if not existing_rows:
            prev_hash = "GENESIS"
        else:
            referenced_prevs = {row[0] for row in existing_rows}
            tail_hash = next((row[1] for row in existing_rows if row[1] not in referenced_prevs), existing_rows[0][1])
            prev_hash = str(tail_hash)

        sanitized = redact_obj(observed_evidence)
        chain_material = canonical_json(
            {
                "prev_hash": prev_hash,
                "tenant_id": tenant_id,
                "run_id": run_id,
                "step_id": step_id,
                "tool_invocation_id": tool_invocation_id,
                "approval_id": approval_id,
                "action_hash": action_hash,
                "outcome": outcome,
                "verification_method": verification_method,
                "observed_evidence": sanitized,
            }
        )
        receipt_hash = hashlib.sha256(chain_material.encode("utf-8")).hexdigest()

        receipt = EvidenceReceipt(
            tenant_id=tenant_id,
            run_id=run_id,
            step_id=step_id,
            tool_invocation_id=tool_invocation_id,
            approval_id=approval_id,
            action_hash=action_hash,
            outcome=outcome,
            verification_method=verification_method,
            observed_evidence_json=sanitized,
            prev_hash=prev_hash,
            receipt_hash=receipt_hash,
        )
        db.add(receipt)
        await db.flush()
        return receipt

    async def verify_chain(self, db: AsyncSession, *, tenant_id: str) -> tuple[bool, int]:
        stmt = select(EvidenceReceipt).where(EvidenceReceipt.tenant_id == tenant_id)
        res = await db.execute(stmt)
        rows = list(res.scalars().all())
        if not rows:
            return True, 0

        by_prev: dict[str, list[EvidenceReceipt]] = {}
        for row in rows:
            material = canonical_json({
                "prev_hash": row.prev_hash,
                "tenant_id": row.tenant_id,
                "run_id": row.run_id,
                "step_id": row.step_id,
                "tool_invocation_id": row.tool_invocation_id,
                "approval_id": row.approval_id,
                "action_hash": row.action_hash,
                "outcome": row.outcome,
                "verification_method": row.verification_method,
                "observed_evidence": row.observed_evidence_json,
            })
            if hashlib.sha256(material.encode("utf-8")).hexdigest() != row.receipt_hash:
                return False, len(rows)
            by_prev.setdefault(row.prev_hash, []).append(row)

        # Every link in a valid linear hash chain must be unique (no forks)
        if any(len(children) != 1 for children in by_prev.values()):
            return False, len(rows)

        visited = 0
        cursor = "GENESIS"
        seen_hashes: set[str] = set()
        while cursor in by_prev:
            nxt = by_prev[cursor][0]
            if nxt.receipt_hash in seen_hashes:
                return False, len(rows)
            seen_hashes.add(nxt.receipt_hash)
            visited += 1
            cursor = nxt.receipt_hash

        return visited == len(rows), len(rows)
