# VAS Deployment Guide (`docs/DEPLOYMENT.md`)

## Deployment Profiles
1. **Local Development**: `sqlite+aiosqlite` or Docker PostgreSQL 16 + pgvector, local Ollama / `fake` fixture provider, `VAS_ALLOW_SEED_USERS=true`.
2. **Private Deployment**: PostgreSQL 16 + pgvector, TLS reverse proxy, strong random `VAS_JWT_SECRET` & `VAS_CREDENTIAL_ENCRYPTION_KEY`, `VAS_ALLOW_SEED_USERS=false`, `VAS_PRIVACY_MODE=local_only` (or explicit remote consent).
3. **Public Hackathon Demo**: `VAS_PUBLIC_DEMO_MODE=true` (disables external writes and repo patch writes), isolated synthetic demo tenant, conservative `VAS_PROVIDER_RPM_CAP=40`, no local-device or private account credentials.

## Local Docker Compose Quick Start
```bash
cp .env.example .env
docker compose -f infra/docker-compose.yml up --build -d
docker compose -f infra/docker-compose.yml exec api alembic -c infra/alembic.ini upgrade head
docker compose -f infra/docker-compose.yml exec api python -m vas_core.db.seed
```

See [docs/HACKATHON_READINESS_REPORT.md](HACKATHON_READINESS_REPORT.md) and [render.yaml](../render.yaml) / [apps/web/vercel.json](../apps/web/vercel.json) for deployment and hardening procedures.
