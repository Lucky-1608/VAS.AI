# VAS Tool Registry & MCP Catalog (`docs/TOOL_REGISTRY.md`)

Every tool executes through the single deterministic `PolicyEngine` -> `ApprovalService` -> `ToolExecutor` choke point ([executor.py](../packages/vas_core/tools/executor.py)).

## Built-In Real Local Tools (`packages/vas_core/tools/builtin.py`)

| Tool Name | Version | Risk Level | Side Effects | Verification / Compensation |
|---|---|---|---|---|
| `document_search` | `1.0.0` | `low` | Read-only (tenant `Artifact` DB) | Schema-validated local excerpt + SHA-256 hash |
| `task_db_lookup` | `1.0.0` | `low` | Read-only (user `PersonalTask` DB) | Schema-validated live row counts & open minutes |
| `safe_calculator` | `1.0.0` | `low` | Pure compute (Python AST allowlist, NO `eval`) | Deterministic arithmetic verification |
| `calendar_lookup` | `1.0.0` | `low` | Read-only (user `CalendarEvent` DB) | Schema-validated local calendar lookup |
| `task_mutate` | `1.0.0` | `medium` *(Approval Required)* | Internal DB write (`PersonalTask`) | Dry-run preview + read-after-write DB verify + compensating delete/revert |
| `calendar_schedule` | `1.0.0` | `medium` *(Approval Required)* | Internal DB write (`CalendarEvent`) | Dry-run preview + read-after-write DB verify + compensating delete |

## MCP & Allowlisted REST (`packages/vas_core/tools/mcp.py`)
- **MCP Client**: Requires explicit `trusted=True` server registration, blocks shell metacharacters in stdio transport, enforces HTTPS + auth for remote HTTP MCP, and filters discovered tools by least-privilege `allowed_tools`.
- **VAS MCP Server Facade**: Exposes only actor-authorized tools behind `PolicyEngine`.
- **Allowlisted REST Adapter**: Requires explicit `allowed_hosts` + `validate_safe_url()` SSRF checks + disabled unverified redirects; never exposes unrestricted HTTP to LLMs.
