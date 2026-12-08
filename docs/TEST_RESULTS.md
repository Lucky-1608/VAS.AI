# VAS Test & Evaluation Results (`docs/TEST_RESULTS.md`)

Recorded from actual command execution on Windows 11 / Python 3.11.15 / Node v24.16.0.

## 1. Automated Verification Matrix

| Check | Exact Command | Observed Result |
|---|---|---|
| **Python Lint** | `.\.venv\Scripts\ruff.exe check packages apps tests evaluations` | `All checks passed!` (exit 0) |
| **OpenAPI Schema** | `.\.venv\Scripts\python.exe -c "from apps.api.main import app; ..."` | `OpenAPI routes: 56 VAS OS API` (exit 0) |
| **Alembic Migration** | `.\.venv\Scripts\alembic.exe -c infra/alembic.ini upgrade head` | `Running upgrade -> 0001_initial_schema` (exit 0, local async SQLite test DB) |
| **Pytest Suite** | `.\.venv\Scripts\pytest.exe -v` | **`19 passed in 17.82s`** (0 failed, 0 skipped) |
| **Evaluation Harness** | `.\.venv\Scripts\python.exe -m evaluations.runner` | **`all_passed: true`** in `1092 ms` (`deterministic_local_fixture`) |
| **Frontend Unit Tests** | `cd apps/web && npm test` | **`6 passed (1 file)`** in `3.99s` (Vitest + React Testing Library) |
| **Frontend Build** | `cd apps/web && npm run build` | `tsc --noEmit && vite build` succeeded in `5.76s` (0 TS errors, route-split chunks, 0 size warnings) |

## 2. Reproducible Evaluation Metrics (`evaluations/runner.py`)
```json
{
  "evaluation_mode": "deterministic_local_fixture",
  "elapsed_ms": 1092,
  "metrics": {
    "plan_cycle_rejected": true,
    "unsafe_shell_rejected": true,
    "unsafe_sql_rejected": true,
    "tool_selection_3plus_real_tools": true,
    "citation_accuracy_ratio": 1.0,
    "analytical_totals_exact": true,
    "multi_agent_beats_single_rubric": true
  },
  "all_passed": true
}
```

## 3. Honest Live-Verification Disclosure
- Automated tests ran against ephemeral local async SQLite + explicit `FakeModelProvider` (`is_fixture=True`) because Docker Desktop daemon and Ollama/cloud API keys were not active in this shell.
- Live PostgreSQL, live Ollama/cloud inference, optional local speech/OCR weights, and Playwright live browser E2E remain `unverified` until those services/credentials are started by the operator.
