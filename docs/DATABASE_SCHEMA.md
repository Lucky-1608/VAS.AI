# VAS Database Schema (`docs/DATABASE_SCHEMA.md`)

Defined in [models.py](../packages/vas_core/db/models.py) and migrated via [0001_initial_schema.py](../infra/alembic/versions/0001_initial_schema.py). All tenant-scoped tables inherit `TenantScopedMixin` (`id` UUID, `tenant_id` indexed, `created_at` UTC, `updated_at` UTC).

| Domain | Tables |
|---|---|
| **Identity & Tenancy** | `tenants`, `users`, `refresh_tokens`, `projects`, `integration_accounts` |
| **VASBrain & Event Bus** | `conversations`, `conversation_messages`, `system_events` |
| **Autonomous Runtime & Agents** | `goals`, `plan_versions`, `runs`, `run_steps`, `step_attempts`, `run_events`, `agent_runs`, `handoff_records`, `artifacts` |
| **Safety, Tools & Evidence** | `tool_invocations`, `approval_requests`, `evidence_receipts` |
| **Personal Intelligence (T7)** | `memory_entries`, `personal_tasks`, `scheduled_reminders`, `calendar_events` |
| **Research Lab (T4)** | `research_sessions`, `research_sources` |
| **Developer Studio (T5)** | `code_review_sessions` |
| **Business Automation (T6)** | `workflow_definitions`, `workflow_runs`, `crm_records` |
| **Analytics Studio (T9)** | `analytics_datasets`, `analytics_query_runs` |
| **Multimodal Center (T11)** | `multimodal_artifacts` |

*Note: Theme 8 retail/support tables were extracted completely into the standalone `customer-operations/` project and do not exist in VAS OS.*
