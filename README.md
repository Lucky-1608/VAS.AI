# VAS.AI — AI Task Automation with Human Approval

VAS helps an operations team turn a brief into a plan while keeping a person in control of changes to the team's task list. A reviewer can edit the task an agent proposes, inspect its risk and arguments, approve or reject the write, and stop a run while it is active. The saved task list and run history show what happened.

**Hackathon theme:** Human-in-the-Loop & Safe Agents (Theme 10).

## Try the approval workflow

1. Choose **Try Demo** to open an isolated guest workspace. In Command Center, enter “Prepare a drainage inspection checklist for the west site” and select **Plan**.
2. Add an **Approval step**. In **Task to save after approval**, enter “Inspect the west culvert before Friday.” Save the new plan version and select **Execute plan**.
3. When the worker pauses, open **Review the pending action in Trust & Approvals**. Check the task title and risk level. Choose **Approve & execute**, then **View saved tasks**. Refresh the page to verify the task appears once.
4. Repeat with a different title and choose **Reject**. The run shows **blocked** and the new task stays unsaved. On a third run, press **Stop** while it is active to cancel pending work.

[Four-minute demo script](docs/DEMO_SCRIPT.md) · [Browser verification checklist](docs/DEMO_CHECKLIST.md)

## Run locally

Use Python 3.11 or 3.12 and Node.js 22. Start in the repository root. This setup uses SQLite and a scripted planner so you can exercise the real worker, approval decisions and database writes without model credentials.

**1. Install dependencies.** Create a virtual environment with `python -m venv .venv`. Activate it with `.\.venv\Scripts\Activate.ps1` in Windows PowerShell or `source .venv/bin/activate` on macOS or Linux. Then run:

```sh
python -m pip install -e ".[dev]"
npm --prefix apps/web ci
```

**2. Configure the demo.** In the repository root, create a local `.env` file with the settings below. If one already exists, edit the relevant entries and keep your other settings.

```dotenv
VAS_ENV=development
VAS_DATABASE_URL=sqlite+aiosqlite:///./data/vas_demo.db
VAS_PRIMARY_PROVIDER=fake
VAS_DEFAULT_MODEL_PROVIDER=fake
VAS_PUBLIC_DEMO_MODE=true
VAS_ALLOW_SEED_USERS=false
```

Create the database directory and apply its migrations:

```sh
python -c "from pathlib import Path; Path('data').mkdir(exist_ok=True)"
python -m alembic -c infra/alembic.ini upgrade head
```

**3. Start the three processes.** Use a separate terminal for each command, all in the repository root. Activate the same virtual environment in both Python terminals.

| Process | Command |
|---|---|
| API | `python -m uvicorn apps.api.main:app --host 127.0.0.1 --port 8000` |
| Background worker | `python -m apps.worker.main` |
| Web app | `npm --prefix apps/web run dev -- --host 127.0.0.1` |

Open the [local web app](http://127.0.0.1:5173) and choose **Try Demo**. If a plan starts but never advances, check the worker terminal and confirm that the API and worker use the same database. The [readiness endpoint](http://127.0.0.1:8000/ready) checks database connectivity. The [interactive API reference](http://127.0.0.1:8000/api/v1/docs) lists the available routes.

## What runs behind the demo

| Component | Responsibility |
|---|---|
| [React frontend](apps/web) | Plan editor, approval preview, Stop control, run timeline and saved tasks |
| [FastAPI backend](apps/api) | Guest sessions, versioned plans, approval decisions and API responses |
| [Durable worker](apps/worker) | Claims runnable steps and records progress, completion or cancellation |
| [Shared runtime](packages/vas_core) | Model routing, tool validation, risk classification, approval checks and persistence |

The policy engine classifies proposed tool actions. Medium- and high-risk actions require explicit approval. An approval is bound to the action payload and is single-use. In the guest demo, reviewers can decide their own reversible checklist tasks inside their temporary workspace. The plan displays its provider and identifies fixture output. For live planning, configure the model endpoint and credentials on the backend. [Security model](docs/SECURITY.md) · [Model configuration](docs/MODEL_GATEWAY.md)

## Verification and deployment

GitHub Actions runs the backend tests against PostgreSQL, tests and builds the frontend, then exercises the judge workflow in Chromium through Nginx with the production containers. The browser test checks desktop approval and persistence after refresh, mobile-width rejection, and cancellation before a task is saved. It uses the offline planner. A public deployment with live inference needs its own end-to-end check. [CI history for main](https://github.com/Lucky-1608/VAS.AI/actions/workflows/ci.yml?query=branch%3Amain)

| Local check | Command from the repository root |
|---|---|
| Backend tests | `python -m pytest -q` |
| Frontend tests | `npm --prefix apps/web test` |
| TypeScript and production build | `npm --prefix apps/web run build` |

For deployment, run migrations and point the API and worker at the same PostgreSQL database. The deployment guide covers the frontend proxy, cookies, model configuration and storage. [Deployment guide](docs/DEPLOYMENT.md) · [Azure and Vercel setup](docs/DEPLOYMENT_AZURE_VERCEL.md) · [Test evidence](docs/IMPLEMENTATION_STATUS.md)
