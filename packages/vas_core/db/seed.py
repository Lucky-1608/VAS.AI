"""Explicit development/demo database seeder (never auto-used in production)."""

from __future__ import annotations

import asyncio
import hashlib
from datetime import timedelta
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from vas_core.auth.security import hash_password
from vas_core.config import get_settings, utc_now
from vas_core.db.base import create_all_tables, get_session_factory
from vas_core.db.models import (
    AnalyticsDataset,
    Artifact,
    CalendarEvent,
    MemoryEntry,
    PersonalTask,
    Project,
    ScheduledReminder,
    Tenant,
    User,
    WorkflowDefinition,
)

EXAMPLES_DIR = Path(__file__).resolve().parents[3] / "examples"


async def seed_demo_data(db: AsyncSession) -> dict[str, str]:
    """Seed two isolated demo tenants, roles, synthetic retail catalog, tasks, and fixtures."""
    settings = get_settings()
    if not settings.allow_seed_users:
        return {"status": "skipped_seed_disabled"}

    existing = await db.execute(select(Tenant).where(Tenant.slug == "demo-alpha"))
    tenant_alpha = existing.scalar_one_or_none()
    if tenant_alpha is not None:
        return {"status": "already_seeded", "tenant_alpha_id": tenant_alpha.id}

    tenant_alpha = Tenant(slug="demo-alpha", name="VAS Demo Alpha (Synthetic)", is_demo=True)
    tenant_beta = Tenant(slug="demo-beta", name="VAS Demo Beta (Isolated)", is_demo=True)
    db.add_all([tenant_alpha, tenant_beta])
    await db.flush()

    # Demo users across roles + second tenant for isolation verification
    users = [
        User(
            tenant_id=tenant_alpha.id,
            email="admin@demo.local",
            display_name="Aria Admin",
            password_hash=hash_password("AdminPass123!"),
            role="admin",
            timezone="UTC",
            proactive_enabled=True,
        ),
        User(
            tenant_id=tenant_alpha.id,
            email="manager@demo.local",
            display_name="Morgan Manager",
            password_hash=hash_password("ManagerPass123!"),
            role="manager",
            timezone="America/New_York",
            proactive_enabled=True,
        ),
        User(
            tenant_id=tenant_alpha.id,
            email="member@demo.local",
            display_name="Devon Student",
            password_hash=hash_password("MemberPass123!"),
            role="member",
            timezone="Asia/Kolkata",
            proactive_enabled=True,
        ),
        User(
            tenant_id=tenant_alpha.id,
            email="peer@demo.local",
            display_name="Sam Teammate",
            password_hash=hash_password("PeerPass123!"),
            role="member",
            timezone="UTC",
            proactive_enabled=False,
        ),
        User(
            tenant_id=tenant_beta.id,
            email="beta.member@demo.local",
            display_name="Beta Isolated User",
            password_hash=hash_password("BetaPass123!"),
            role="admin",
            timezone="UTC",
        ),
    ]
    db.add_all(users)
    await db.flush()

    admin_user = users[0]
    member_user = users[2]

    project = Project(
        tenant_id=tenant_alpha.id,
        owner_id=member_user.id,
        name="Hackathon 2026 Launch",
        description="Student/developer preparation workspace for AI Agents Hackathon.",
        domain="personal",
    )
    db.add(project)
    await db.flush()

    # Seed local documents as Artifacts for real document_search tool
    req_path = EXAMPLES_DIR / "hackathon_requirements.md"
    req_text = req_path.read_text(encoding="utf-8") if req_path.exists() else "Hackathon requirements fixture."
    spec_path = EXAMPLES_DIR / "synthetic_server_spec.md"
    spec_text = spec_path.read_text(encoding="utf-8") if spec_path.exists() else "Synthetic server spec."

    db.add_all(
        [
            Artifact(
                tenant_id=tenant_alpha.id,
                owner_id=member_user.id,
                domain="personal",
                kind="document",
                title="hackathon_requirements.md",
                mime_type="text/markdown",
                content_hash=hashlib.sha256(req_text.encode("utf-8")).hexdigest(),
                storage_path=str(req_path),
                content_text=req_text,
                metadata_json={"source": "examples", "synthetic": True},
            ),
            Artifact(
                tenant_id=tenant_alpha.id,
                owner_id=member_user.id,
                domain="research",
                kind="document",
                title="synthetic_server_spec.md",
                mime_type="text/markdown",
                content_hash=hashlib.sha256(spec_text.encode("utf-8")).hexdigest(),
                storage_path=str(spec_path),
                content_text=spec_text,
                metadata_json={"source": "examples", "synthetic": True},
            ),
        ]
    )

    # Seed Personal Workspace memory, tasks, and reminder (Theme 7)
    now = utc_now()
    db.add_all(
        [
            MemoryEntry(
                tenant_id=tenant_alpha.id,
                user_id=member_user.id,
                memory_type="preference",
                key="deep_work_window",
                content="Prefers 90-minute deep-work coding blocks in the morning (09:00-12:00 local time).",
                source="user_confirmed",
                provenance="seed_onboarding",
                confidence=1.0,
                user_confirmed=True,
                consent_granted=True,
            ),
            MemoryEntry(
                tenant_id=tenant_alpha.id,
                user_id=member_user.id,
                memory_type="goal",
                key="hackathon_target",
                content="Submit verified VAS OS multi-agent demo with 3+ real tools before 2026-12-19.",
                source="user_confirmed",
                provenance="seed_onboarding",
                confidence=1.0,
                user_confirmed=True,
                consent_granted=True,
            ),
            PersonalTask(
                tenant_id=tenant_alpha.id,
                user_id=member_user.id,
                title="Verify multi-agent critique loop tests",
                description="Run pytest on Theme 3 planner/specialist/reviewer orchestration.",
                category="hackathon",
                priority=1,
                estimated_minutes=60,
                status="todo",
                due_at=now + timedelta(days=2),
            ),
            PersonalTask(
                tenant_id=tenant_alpha.id,
                user_id=member_user.id,
                title="Record 4-minute live VAS OS demo video",
                description="Capture multimodal upload, plan edit, approval gate, and verified summary.",
                category="hackathon",
                priority=1,
                estimated_minutes=90,
                status="todo",
                due_at=now + timedelta(days=5),
            ),
            PersonalTask(
                tenant_id=tenant_alpha.id,
                user_id=member_user.id,
                title="Audit API token redaction in logs",
                description="Confirm no JWT or API key strings leak to traces.",
                category="security",
                priority=2,
                estimated_minutes=30,
                status="done",
                due_at=now - timedelta(days=1),
                completed_at=now - timedelta(hours=12),
            ),
            ScheduledReminder(
                tenant_id=tenant_alpha.id,
                user_id=member_user.id,
                title="Morning Hackathon Standup Check",
                message="Review today's high-priority tasks and remaining budget before deep work.",
                channel="in_app",
                timezone="Asia/Kolkata",
                recurrence="daily",
                scheduled_for=now + timedelta(hours=12),
                dedup_key=f"seed-morning-{member_user.id}",
                status="scheduled",
                delivery_status="pending",
            ),
            CalendarEvent(
                tenant_id=tenant_alpha.id,
                user_id=member_user.id,
                title="Hackathon Architecture Sync",
                description="Review VAS multi-agent demo script and verification tests.",
                start_at=now + timedelta(days=1, hours=3),
                end_at=now + timedelta(days=1, hours=4),
                timezone="Asia/Kolkata",
            ),
            CalendarEvent(
                tenant_id=tenant_alpha.id,
                user_id=admin_user.id,
                title="VAS Release Readiness Review",
                description="Final security and evaluation audit prior to demo recording.",
                start_at=now + timedelta(days=2, hours=2),
                end_at=now + timedelta(days=2, hours=3),
                timezone="UTC",
            ),
        ]
    )

    # Seed Theme 6 Agency Onboarding Workflow Definition
    db.add(
        WorkflowDefinition(
            tenant_id=tenant_alpha.id,
            slug="agency-client-onboarding",
            name="Agency Client Enquiry & Onboarding",
            version=1,
            trigger_type="form_or_webhook",
            published=True,
            created_by=admin_user.id,
            steps_json=[
                {"id": "extract", "type": "structured_extract", "label": "Extract client & project requirements"},
                {"id": "validate", "type": "deterministic_validate", "label": "Validate required fields & budget rules"},
                {"id": "dedup", "type": "crm_lookup", "label": "Check existing CRM records"},
                {"id": "draft", "type": "draft_onboarding", "label": "Create draft plan & welcome email"},
                {"id": "approve", "type": "manager_approval", "label": "Manager approval before finalizing CRM"},
            ],
        )
    )

    # Seed Theme 9 Sample CSV Dataset record
    csv_path = EXAMPLES_DIR / "agency_sales_metrics.csv"
    if csv_path.exists():
        csv_bytes = csv_path.read_bytes()
        db.add(
            AnalyticsDataset(
                tenant_id=tenant_alpha.id,
                owner_id=admin_user.id,
                name="Agency Sales & Onboarding Metrics (2026 Q3-Q4 Synthetic)",
                table_name="agency_sales_metrics",
                version=1,
                content_hash=hashlib.sha256(csv_bytes).hexdigest(),
                storage_path=str(csv_path),
                row_count=11,
                columns_json=[
                    {"name": "month", "dtype": "Utf8", "nulls": 0},
                    {"name": "region", "dtype": "Utf8", "nulls": 0},
                    {"name": "service_line", "dtype": "Utf8", "nulls": 0},
                    {"name": "deals_closed", "dtype": "Int64", "nulls": 0},
                    {"name": "revenue_usd", "dtype": "Int64", "nulls": 0},
                    {"name": "cost_usd", "dtype": "Int64", "nulls": 0},
                    {"name": "avg_onboarding_days", "dtype": "Float64", "nulls": 1},
                ],
                profile_json={"synthetic": True, "missing_values_total": 1, "source": "examples/agency_sales_metrics.csv"},
            )
        )

    await db.commit()
    return {
        "status": "seeded",
        "tenant_alpha_id": tenant_alpha.id,
        "tenant_beta_id": tenant_beta.id,
    }


async def seed_isolated_workspace(
    db: AsyncSession,
    *,
    tenant_id: str,
    user_id: str,
    is_guest: bool = False,
) -> None:
    """Seed safe read-only example documents, workflow blueprint, dataset, and a sample task into an isolated tenant."""
    now = utc_now()
    req_path = EXAMPLES_DIR / "hackathon_requirements.md"
    req_text = req_path.read_text(encoding="utf-8") if req_path.exists() else "Hackathon requirements fixture."
    spec_path = EXAMPLES_DIR / "synthetic_server_spec.md"
    spec_text = spec_path.read_text(encoding="utf-8") if spec_path.exists() else "Synthetic server spec."

    db.add_all(
        [
            Artifact(
                tenant_id=tenant_id,
                owner_id=user_id,
                domain="personal",
                kind="document",
                title="hackathon_requirements.md",
                mime_type="text/markdown",
                content_hash=hashlib.sha256(req_text.encode("utf-8")).hexdigest(),
                storage_path=str(req_path),
                content_text=req_text,
                metadata_json={"source": "examples", "synthetic": True},
            ),
            Artifact(
                tenant_id=tenant_id,
                owner_id=user_id,
                domain="research",
                kind="document",
                title="synthetic_server_spec.md",
                mime_type="text/markdown",
                content_hash=hashlib.sha256(spec_text.encode("utf-8")).hexdigest(),
                storage_path=str(spec_path),
                content_text=spec_text,
                metadata_json={"source": "examples", "synthetic": True},
            ),
            PersonalTask(
                tenant_id=tenant_id,
                user_id=user_id,
                title="Review VAS multi-agent execution trace",
                description="Starter task for inspecting Planner -> Specialist -> Reviewer collaboration.",
                category="demo" if is_guest else "general",
                priority=1,
                estimated_minutes=30,
                status="todo",
                due_at=now + timedelta(days=2),
            ),
            WorkflowDefinition(
                tenant_id=tenant_id,
                slug="agency-client-onboarding",
                name="Agency Client Enquiry & Onboarding",
                version=1,
                trigger_type="form_or_webhook",
                published=True,
                created_by=user_id,
                steps_json=[
                    {"id": "extract", "type": "structured_extract", "label": "Extract client & project requirements"},
                    {"id": "validate", "type": "deterministic_validate", "label": "Validate required fields & budget rules"},
                    {"id": "dedup", "type": "crm_lookup", "label": "Check existing CRM records"},
                    {"id": "draft", "type": "draft_onboarding", "label": "Create draft plan & welcome email"},
                    {"id": "approve", "type": "manager_approval", "label": "Manager approval before finalizing CRM"},
                ],
            ),
        ]
    )

    csv_path = EXAMPLES_DIR / "agency_sales_metrics.csv"
    if csv_path.exists():
        csv_bytes = csv_path.read_bytes()
        db.add(
            AnalyticsDataset(
                tenant_id=tenant_id,
                owner_id=user_id,
                name="Agency Sales & Onboarding Metrics (2026 Q3-Q4 Synthetic)",
                table_name="agency_sales_metrics",
                version=1,
                content_hash=hashlib.sha256(csv_bytes).hexdigest(),
                storage_path=str(csv_path),
                row_count=11,
                columns_json=[
                    {"name": "month", "dtype": "Utf8", "nulls": 0},
                    {"name": "region", "dtype": "Utf8", "nulls": 0},
                    {"name": "service_line", "dtype": "Utf8", "nulls": 0},
                    {"name": "deals_closed", "dtype": "Int64", "nulls": 0},
                    {"name": "revenue_usd", "dtype": "Int64", "nulls": 0},
                    {"name": "cost_usd", "dtype": "Int64", "nulls": 0},
                    {"name": "avg_onboarding_days", "dtype": "Float64", "nulls": 1},
                ],
                profile_json={"synthetic": True, "missing_values_total": 1, "source": "examples/agency_sales_metrics.csv"},
            )
        )
    await db.flush()


async def _main() -> None:
    await create_all_tables()
    factory = get_session_factory()
    async with factory() as session:
        result = await seed_demo_data(session)
        print(result)


if __name__ == "__main__":
    asyncio.run(_main())
