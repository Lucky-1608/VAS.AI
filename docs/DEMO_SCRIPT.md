# VAS — 3-to-5 Minute Live Hackathon Demo Script

> **Target Length**: `4:10` (strictly live functionality against running FastAPI + Oracle Cloud Ollama `qwen3.6:35b` + React/Vite UI — zero fake spinners or mocked slides).  
> **Pre-Demo Setup**: Start backend (`uvicorn apps.api.main:app --host 127.0.0.1 --port 8000`) and frontend (`npm run dev -- --host 127.0.0.1 --port 5173`), verify `.env` has `ORACLE_OLLAMA_API_KEY`, and open `http://127.0.0.1:5173/`.

---

### `0:00 – 0:20` — Introduce the Problem & VAS
- **Screen**: Sign-in screen (`/`) → sign in as `admin@demo.local` (`demo-alpha`) → Command Center Idle view (`VasIntelligenceCore`, quiet graphite workspace, top-bar **`• Oracle connected qwen3.6:35b`** pill).
- **Narration**: *"Knowledge and engineering work is fragmented across documents, databases, code reviews, workflows, and disconnected chatbots that can't plan, verify, or safely act. This is **VAS** — an independent autonomous multi-agent intelligence platform where you talk to one unified assistant backed by a deterministic execution and safety runtime."*

### `0:20 – 0:40` — Explain the Central Intelligence Architecture
- **Screen**: Click the **`• Oracle connected qwen3.6:35b`** status pill to briefly open **Models & Settings** (`/settings`), showing the live Oracle self-hosted Ollama connection (`https://jarvis-ollama-in.duckdns.org/v1`, discovered model `qwen3.6:35b`, measured latency, server-side-only credentials, automatic fallback), then press `⌘K` / `Ctrl+K` to jump back to **Command Center**.
- **Narration**: *"Every interaction flows through `VASBrain` and a backend-only Model Gateway connected to our self-hosted Oracle Cloud `qwen3.6:35b` model. Zero API keys ever touch the browser. VAS dynamically chooses between direct deterministic tools, conversational LLM reasoning, specialist agents, multi-agent collaboration, or approval-gated workflows."*

### `0:40 – 1:10` — Submit a Natural-Language Goal & Display the Editable Plan
- **Screen**: In **Command Center**, enter:  
  `Read our hackathon requirements brief, inspect open tasks, and calculate total budget 120 + 35 + 45.`  
  Click **Plan** to open the Split-View **Execution Plan (v1)**. Edit a step title, click **`+ Approval step`** to add a medium-risk `task_mutate` write step, and click **Save v2**.
- **Narration**: *"Instead of blindly firing actions, VAS generates a schema-validated, cycle-checked dependency DAG tailored to our goal. I can inspect the assigned agent, tool, and deterministic risk level for every step, edit the plan to version 2, and add a medium-risk write step before anything runs."*

### `1:10 – 2:00` — Multi-Agent Collaboration & 3+ Real Tool Calls
- **Screen**: Open **System → Agent Studio** (`/agents`). Keep *"Include intentional omission to test reviewer critique loop"* checked, click **Run collaboration**. Wait for the live React Flow handoff graph (`VAS Brain → Planner → Specialist → Reviewer [revise] → Specialist → Reviewer [accept]`). Click two nodes to show their persisted outputs. Briefly show the **Integrations** (`/integrations`) tool loop executing `document_search`, `task_db_lookup`, and `safe_calculator`.
- **Narration**: *"Under the hood, Planner, Specialist, and Reviewer collaborate inside one central runtime using three real schema-validated tools—searching persisted documents, querying the task database, and evaluating math via an AST-safe calculator. When the Reviewer spots an omission, it triggers a bounded revision loop until the output is verified."*

### `2:00 – 2:35` — Visible Execution Traces, Observations & Intermediate Artifacts
- **Screen**: Return to **Command Center** (`/`). Submit a live conversational query to Oracle `qwen3.6:35b` and a direct calculation (`calculate (120 + 35 + 45) * 2`). Expand **Execution trace** to reveal mode, assigned specialists, redacted tool arguments, actual tool observations, duration in milliseconds, and verification state; toggle the right **Execution Context** drawer.
- **Narration**: *"Nothing is a black box. Every run shows exact assigned specialists, redacted tool arguments, real tool observations, timings, and verification status—without ever exposing private chain-of-thought or simulated progress."*

### `2:35 – 3:10` — Human-in-the-Loop Approval, Rejection & Failure Recovery
- **Screen**: In Command Center's Execution Plan drawer, check *"Test recovery with controlled transient step failure"* and click **Execute plan**. Show the calculator step recovering via bounded retry while the medium-risk `task_mutate` step pauses (`Awaiting approval`). Click the **`1 pending`** header badge → **Trust & Approvals** (`/trust`). Point out **Requested operation, Responsible agent, Target resource, Risk level, Reversibility, Expected consequences, and Redacted arguments** plus the **SHA-256 binding**. Click **Approve & execute once** (or **Reject** on a second item) and show **`Evidence chain verified`**.
- **Narration**: *"When a step hits a transient failure, VAS performs bounded recovery. When it reaches a medium- or high-risk write, the deterministic Policy Engine pauses execution. Here in Trust & Approvals, the operator sees the exact agent, target, redacted arguments, consequences, and reversibility before approving once—or rejecting to block execution completely—with every result recorded in a tamper-evident hash chain."*

### `3:10 – 3:50` — Specialist Workspaces Showcase (Research, Analytics, Developer, Multimodal)
- **Screen**: Fast 10-second tour of live features:
  1. **Research** (`/research`) → click **Synthesize** → click a citation to inspect provenance & show detected VRAM/context window contradictions.
  2. **Analytics** (`/analytics`) → click **Run query** (`Show total revenue_usd by region`) → show AST-guarded SQL + Recharts bar chart + **Scan anomalies**.
  3. **Developer** (`/developer`) → click **Analyze snapshot** in Monaco Editor → show line-verified SQL injection / division-by-zero findings and click **Test patch policy gate** (blocked `403`).
- **Narration**: *"The same core runtime powers specialized workspaces: cited multi-source research with contradiction detection, read-only SQL analytics with anomaly scans, and read-only static PR review that refuses to auto-merge or mutate code."*

### `3:50 – 4:10` — Summary & Close
- **Screen**: Return to **Command Center** (`/`).
- **Narration**: *"VAS brings ten hackathon capabilities together into one calm, verifiable, human-safe multi-agent platform—backed by real tools, live Oracle Cloud `qwen3.6:35b` inference, and deterministic security. Thank you."*
