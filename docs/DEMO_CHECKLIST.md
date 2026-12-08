# VAS — Hackathon Demo & Recording Checklist

## 1. Pre-Recording Environment Checks
- [ ] Confirm `.env` contains `ORACLE_OLLAMA_API_KEY` and **do NOT open `.env` on screen during recording**.
- [ ] Start FastAPI backend cleanly so it loads the latest `.env`:
  ```powershell
  .\.venv\Scripts\uvicorn.exe apps.api.main:app --host 127.0.0.1 --port 8000
  ```
- [ ] Start Vite frontend dev server (or production preview):
  ```powershell
  cd apps/web
  npm run dev -- --host 127.0.0.1 --port 5173
  ```
- [ ] Verify top-bar Model Status Pill reads **`• Oracle connected qwen3.6:35b`** (click **Test connection** in **Models & Settings** if needed).
- [ ] Confirm browser zoom is `100%` at `1440×900` or `1920×1080` and hide personal bookmarks/notifications.

## 2. Live Functionality Verification During Recording
- [ ] Sign-in screen renders cleanly (`VasMark`, centered graphite card) and authenticates with `admin@demo.local`.
- [ ] Command Center displays real live Oracle `qwen3.6:35b` conversational response + deterministic calculation (`0 LLM tokens`).
- [ ] Goal submission generates an editable DAG plan (`v1` → edit + add approval step → `v2`).
- [ ] Agent Studio runs Planner → Specialist → Reviewer with visible critique revision handoff graph.
- [ ] Integrations / Tool loop runs at least 3 real tools (`document_search`, `task_db_lookup`, `safe_calculator`) and displays real observations.
- [ ] Execution Trace accordion displays mode, assigned specialists, redacted args, tool observations, and timing.
- [ ] Controlled transient failure triggers bounded recovery; medium-risk write pauses for approval.
- [ ] Trust & Approvals displays requested operation, responsible agent, target, redacted args, risk level, consequences, reversibility, and working Approve/Reject controls + verified evidence chain.
- [ ] Specialist tour demonstrates live Research contradictions/citations, Analytics SQL + chart, and Developer read-only PR findings + policy-blocked patch write.

## 3. Security & Privacy Scrub Before Publishing
- [ ] Verify no terminal window or screen frame shows `ORACLE_OLLAMA_API_KEY`, JWT tokens, or private personal data.
- [ ] Verify DevTools Network/Application tabs are closed (or never reveal auth headers/cookies).

## 4. Manual Recording & Upload Steps Remaining for Operator
1. Record the 3–5 minute walkthrough using OBS Studio / Windows Snipping Tool / Loom following [docs/DEMO_SCRIPT.md](DEMO_SCRIPT.md).
2. Upload the MP4 to YouTube (Unlisted/Public), Loom, or Google Drive with view access enabled.
3. Paste the verified video URL into Section 19 of [README.md](../README.md) and your hackathon submission form.
