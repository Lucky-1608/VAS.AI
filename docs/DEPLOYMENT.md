# VAS Deployment Guide

The supported layouts are a same-origin Docker Compose development stack and a separate Vercel frontend / Render API and worker. The templates are deployment inputs; they are not evidence that public infrastructure has been deployed or verified.

## Local Docker Compose

From the repository root:

```bash
cp .env.example .env
# Configure VAS_DATABASE_URL for a reachable PostgreSQL database.
# Set VAS_PRIMARY_PROVIDER=fake for offline inference.
docker compose -f infra/docker-compose.yml up --build -d
docker compose -f infra/docker-compose.yml logs migrate
curl --fail http://localhost:5173/health
curl --fail http://localhost:5173/ready
```

Compose uses PostgreSQL from VAS_DATABASE_URL and runs `alembic upgrade head` in a one-shot `migrate` service, and only starts the API and worker after that migration succeeds. The development environment explicitly enables synthetic seed accounts; API startup seeds them when `VAS_ALLOW_SEED_USERS=true`. An additional seed command is unnecessary. Set `VAS_PRIMARY_PROVIDER=fake` to keep model output labeled as a local fixture without contacting an inference service.

Open `http://localhost:5173`. The web image includes [the Nginx configuration](../infra/nginx.conf), which serves static files and the React application, forwards `/api/`, `/health`, and `/ready` to `api:8000`, and disables proxy buffering for SSE. Deep links such as `/app/analytics` load the SPA. Missing `/assets/` files return 404 rather than HTML. Leave `VITE_API_BASE_URL` unset for this same-origin layout.

The API remains directly reachable at `http://localhost:8000`, including `/api/v1/docs`. The worker image contains its current `apps.api.deps` dependency. Both Python images load the copied source through `PYTHONPATH`, so the bundled `examples/` files are available to isolated demo tenants and analytics.

The configured PostgreSQL service persists database records. Uploaded files also need a persistent, accessible `VAS_STORAGE_ROOT` for long-lived operation; the supplied development stack does not configure shared production object storage. Preserve that storage together with the database when backing up.

## Database migrations and existing installations

Run migrations before releasing an API or worker version:

```bash
alembic -c infra/alembic.ini upgrade head
alembic -c infra/alembic.ini current
```

`VAS_DATABASE_URL` is read from the environment or `.env`. Raw provider URLs beginning with `postgresql://` or `postgres://` are normalized to `postgresql+asyncpg://` by both the application and Alembic. Parsing changes only the driver; it preserves escaped credentials, host, port, database, and query parameters. Existing explicit async driver URLs and `sqlite+aiosqlite://` URLs continue to work. Use asyncpg-supported connection options when supplying custom query parameters.

The existing revision IDs remain `0001_initial_schema` and `0002_guest_session_fields`; the current head is the additive `0003_plan_provenance`:

- `0001` contains a frozen schema instead of importing the current application models. New model changes must use new migrations. Its create operations also accept tables/indexes created by the previous startup `create_all` path.
- `0002` adds only absent `users.is_guest` and `users.expires_at` columns. Databases already stamped at `0001` with either or both guest columns retain their rows and existing guest values.
- `0003` adds `plan_versions.provenance_json`, initializing existing rows to `{}` (unknown historical provenance). Existing values from startup-created schemas are preserved. Planner provenance is stored separately from editable steps.
- An unversioned database initialized by the previous application can run the same online upgrade. Existing tables are retained. This compatibility path does not repair arbitrary schema drift; inspect unexpected differences before proceeding.

No database reset, table deletion, or blind `alembic stamp head` is required to resolve the former duplicate-column failure. Back up an existing database before applying a release migration. Offline `--sql` output targets the frozen schema; use the normal online upgrade for legacy databases because it inspects existing guest columns.

For an isolated SQLite check without PostgreSQL:

```bash
VAS_DATABASE_URL=sqlite+aiosqlite:////tmp/vas-migration-check.db \
  alembic -c infra/alembic.ini upgrade head
pytest -q tests/test_deployment_regressions.py
```

Use a fresh temporary path for the smoke check. The regression tests create their own temporary databases and check fresh installs, repeat upgrades, older `0001` databases with partial/already-present guest fields, an unversioned startup-created database, and retained user records.

## Render API and worker

[render.yaml](../render.yaml) defines the API, worker, and PostgreSQL database. The API's health check is `/health`, and its pre-deploy command applies migrations. Readiness is `/ready`. The obsolete `/healthz` and `/readyz` paths are not API routes.

Configure these values before a release:

| Setting | API | Worker |
|---|---|---|
| `VAS_ENV` | `production` | `production` |
| `VAS_DATABASE_URL` | Render database connection string | Same database |
| `VAS_ALLOW_SEED_USERS` | `false` | `false` |
| `VAS_PUBLIC_DEMO_MODE` | `true` for the constrained public demo | Same policy |
| `VAS_JWT_SECRET` | Generated server secret | Referenced from API service |
| `VAS_WEBHOOK_SIGNING_SECRET` | Generated server secret | Referenced from API service |
| `VAS_CORS_ORIGINS` | Exact frontend origin, e.g. `https://vas.example.com` | Not used by worker |
| `VAS_COOKIE_SAMESITE` | `none` for cross-site Vercel/Render; `lax` for same-site hosting | Not used by worker |
| `VAS_COOKIE_SECURE` | `true` with HTTPS | Not used by worker |
| `VAS_PRIMARY_PROVIDER` | `fake` for fixture smoke tests, or configured provider | Same provider |
| `ORACLE_OLLAMA_BASE_URL`, `ORACLE_OLLAMA_API_KEY`, `ORACLE_OLLAMA_MODEL` | Set only on backend services for actual inference | Matching backend configuration |

The Blueprint leaves sensitive provider settings for the operator to supply. Never put API keys, database passwords, encryption keys, or JWT secrets in Vite variables. If a feature requires encrypted credentials, supply a valid server-side `VAS_CREDENTIAL_ENCRYPTION_KEY` as well.

Render supports the pre-deploy step for paid web/private services and background workers. Confirm the selected service plan supports it; a free web service needs an equivalent controlled migration step before its release. The Blueprint's free database setting does not imply the API and worker have no hosting cost. See [Render's deployment lifecycle](https://render.com/docs/deploys) and [Blueprint reference](https://render.com/docs/blueprint-spec).

The Compose dependency graph does not apply to Render's independently deployed services. On first provision, keep the worker stopped until the API migration has completed successfully, then start it. For subsequent releases, apply schema changes compatible with the still-running version before switching API/worker code. Do not run concurrent migration commands against the same database.

Production uses `VAS_ALLOW_SEED_USERS=false`; the known development admin passwords must not be enabled on a public instance. Use normal registration or the isolated guest-session flow for the public demo. `VAS_PUBLIC_DEMO_MODE` keeps the application's public-demo policy active; it does not replace production credentials, storage, and deployment verification.

## Vercel frontend with an external API

Use `apps/web` as the Vercel project root, `npm run build` as the build command, and `dist` as the output directory. Set the frontend build-time variable to the API origin, without `/api/v1`:

```dotenv
VITE_API_BASE_URL=https://your-api.example.com
```

Use the actual Render hostname or a configured API custom domain. Rebuild the frontend after changing this value. The API client applies it to authentication, JSON requests, SSE, uploads, and exports. An empty value selects same-origin requests for Vite development and Docker Compose.

[apps/web/vercel.json](../apps/web/vercel.json) retains the standard SPA fallback to `/index.html`. Vercel gives existing files precedence over rewrites, so built JavaScript, CSS, and public assets remain available. The fallback does not implement an API proxy; the frontend's explicit API origin is what connects this separate-host layout. See [Vercel's Vite SPA guidance](https://vercel.com/docs/frameworks/frontend/vite) and [rewrite precedence](https://vercel.com/docs/project-configuration/vercel-json#rewrites).

The API's `VAS_CORS_ORIGINS` must match the final frontend origin exactly, including scheme and any nondefault port, without a path or trailing slash. Add only approved preview origins when using previews. Credentialed browser requests require the matching allow-origin response; wildcard CORS is unsuitable.

Separate `vercel.app` and `onrender.com` hosts need HTTPS cookies with `SameSite=None; Secure`. The frontend includes credentials on its requests and the API validates browser origins for mutations. Browsers can still block third-party cookies independently of those flags; verify login, refresh, and session restoration in the supported browsers. Same-site custom domains or a same-origin reverse proxy avoid that cross-site cookie dependency.

## API smoke checks and Postman

The expected public checks are:

| Request | Expected response |
|---|---|
| `GET /health` | HTTP 200, `{"status":"ok"}` |
| `GET /ready` | HTTP 200, `{"status":"ready"}` when the database is reachable |
| `GET /api/v1/openapi.json` | API contract JSON |
| `GET /api/v1/brain/conversations` | Authenticated user's conversation list |

Import [the Postman collection](api/VAS_Hackathon_Collection.postman_collection.json) and [sanitized environment template](api/VAS_Local.postman_environment.json). Set `base_url` to the API origin and enter the local demo password. Run folders in order against an isolated seeded development instance. Login saves the tokens; logout is last. All 28 requests assert their expected status plus a response contract or a meaningful result, including the deterministic calculation, persisted conversation, approval-required response, rejection, and evidence-chain verification.

The collection's provider diagnostics folder is skipped unless `run_live_provider_checks=true`. Enabling it can contact the configured provider, and the live discovery assertion requires a successful connection and nonempty model list. Keep that flag false for an offline fixture run. Do not run seeded-account collection assumptions against the production profile where seed users are disabled.

After deploying, verify a frontend deep-link reload, a static JS asset, login/refresh/logout, an authenticated workspace read, file upload/export, and SSE delivery from the deployed browser origin. These checks distinguish correct API routing and cookie configuration from a frontend that merely renders its shell.

## Validation boundaries

The automated regression checks use isolated SQLite databases and an in-process FastAPI client. PostgreSQL SQL generation can be checked without a live database, but that does not verify PostgreSQL execution. A Python import/worker check using the Docker-copied files does not replace a Docker image build.

Observed during the 2026-12-08 repair:

| Check | Observed result |
|---|---|
| `.venv/bin/pytest -q tests/test_deployment_regressions.py` | 14 passed; migrations through `0003`, retained records/provenance, URL components, and Postman route contracts |
| Local Postman response/script harness | 26 requests and 54 assertions passed using isolated SQLite, FastAPI ASGI transport, and the fake provider; 2 optional provider requests skipped; Postman/Newman itself was not run |
| Alembic `upgrade head --sql` with a raw PostgreSQL URL | PostgreSQL SQL compiled through `0003`, including both guest columns and the JSON provenance default |
| Worker source packaging smoke check | Imports resolve from the worker Dockerfile's copied tree; CSV examples present; an isolated idle worker tick returned zero steps/reminders |
| Compose/Render YAML and Vercel JSON | Parsed successfully; Compose API/worker migration dependencies checked |

In the current repair environment, Docker, PostgreSQL server/client tools, and Nginx are unavailable. Container builds, `nginx -t`, a live PostgreSQL migration, and public Vercel/Render deployment are therefore unverified. Complete those environment-specific checks before marking a public deployment live-verified. See [the implementation status](IMPLEMENTATION_STATUS.md) for current application evidence.
