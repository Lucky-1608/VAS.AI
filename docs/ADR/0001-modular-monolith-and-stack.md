# ADR-0001: Modular Monolith + Durable Worker & Stack Choices

- **Status**: Accepted
- **Date**: 2026-12-08

## Context
VAS OS must cover 11 distinct hackathon themes while sharing a single policy engine, tool registry, model gateway, durable planner, and multi-agent orchestrator. Spinning up 11 microservices would introduce unnecessary operational complexity and risk inconsistent security enforcement.

## Decision
1. **Repository Layout**: Monorepo with `packages/vas_core`, `apps/api` (FastAPI), `apps/worker`, `apps/web` (React 19 + TypeScript + Vite + Tailwind CSS), `infra`, `tests`, `examples`, `docs`.
2. **Backend Stack**: Python 3.11+, FastAPI, SQLAlchemy 2.0 (async), Alembic, Pydantic v2, PostgreSQL (+ optional pgvector). Redis is optional (Docker Compose profile `redis`), never the source of truth for jobs or approvals.
3. **Database Compatibility Note**: Production and Docker Compose run PostgreSQL (`postgresql+asyncpg://`). Because Docker Desktop is not running during initial local unit verification on this workstation, the SQLAlchemy models use dialect-portable UUID/JSON/DateTime types so that:
   - Real PostgreSQL DDL and Alembic migrations are generated and verified for PostgreSQL (`psycopg` / `asyncpg`).
   - Automated CI/local unit & integration tests can run both against PostgreSQL (when `TEST_DATABASE_URL` points to Postgres) and against an ephemeral async SQLite database only when explicitly labeled as non-Postgres unit-test mode, while marking PostgreSQL live-DB verification honestly until executed against a running Postgres container.
4. **Password Hashing & Auth**: Argon2id (`argon2-cffi`) with JWT access tokens (`PyJWT`) and DB-backed opaque/hashed rotating refresh tokens.
5. **Analytics Engine**: DuckDB (with external access disabled) + Polars + SQLGlot for deterministic AST validation of read-only `SELECT` queries.
6. **Frontend**: React + TypeScript + Vite + Tailwind CSS + Recharts + Lucide icons + optional animated Canvas/WebGL VAS orb with `prefers-reduced-motion` and non-WebGL fallback.

## Consequences
- Single enforcement point for auth, policy, and audit across all 11 domains.
- Clean separation of concerns without distributed-systems overhead.
- Clear honesty gap tracked in `docs/IMPLEMENTATION_STATUS.md` whenever Postgres/Ollama/live cloud credentials are not active in the current shell.
