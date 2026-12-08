# VAS Frontend Design & UX Audit (`docs/FRONTEND_DESIGN_AUDIT.md`)

Audit performed by running the live local VAS FastAPI backend (`127.0.0.1:8000`) and Vite frontend (`127.0.0.1:5173`) and capturing rendered screenshots at **Desktop (`1440×900`)**, **Tablet (`768×1024`)**, and **Mobile (`390×844`)**.

## Baseline Screenshots Captured
- Desktop Sign-in (`1440×900`), Command Center Idle (`1440×900`), Agent Studio (`1440×900`), Settings (`1440×900`)
- Tablet Command Center (`768×1024`)
- Mobile Command Center (`390×844`)

## Specific Problems Identified (Why It Looked AI-Generated)

### 1. Visual Clichés & Redundancy
- **Duplicate glowing orb**: Desktop Command Center rendered a large purple wireframe WebGL sphere in the center canvas *and* an identical smaller purple orb pinned permanently in the right-hand "Live Intelligence Context" panel.
- **Generic dark-card SaaS boilerplate**: Every workspace relied on identical rounded `#131620` boxes with 1px hairlines and flat `#8B5CF6` buttons, creating visual monotony rather than purpose-built environments.
- **Unstyled native chrome**: Bright-white default Windows scrollbars appeared across dark containers, and Agent Studio rendered two adjacent white scrollbars via nested scroll containers. Unstyled OS blue checkboxes clashed with the dark palette.

### 2. Information Architecture & Layout Waste
- **13 flat ungrouped sidebar links with cryptic internal tags**: Primary navigation dumped 13 items in one unbroken list labeled with internal hackathon track IDs (`Brain`, `42`, `T4`, `T5`, `T6`, `T7`, `T9`, `T2`, `T11`, `Mem`, `T10`, `Ops`, `GW`).
- **Permanent 270px empty right rail**: Occupied ~19% of desktop width across every workspace even when completely idle (`Standby`, `No tools executed`), cramping primary content.
- **Exposed implementation jargon**: UI copy exposed framework/API internals (`"Interactive collaboration graph (React Flow)"`, `"Retrieved live from /api/v1/agents/roster"`, `"Direct calculation (0 LLM)"`, raw `deterministic_service` / `reasoning_agent` snake_case badges).

### 3. Command Composer & Responsive Breakdowns
- **Tablet (`768×1024`)**: Inline row layout crushed the textarea narrow enough to wrap placeholder text onto 3 lines with a bright-white scrollbar inside a 2-line input.
- **Mobile (`390×844`)**: Oversized idle orb + 4-line subtitle + 7 wrapping prompt pills collided vertically with the bottom composer, clipping the 7th pill behind the composer. The composer itself stretched to ~185px tall across 3 lopsided rows.

### 4. Runtime & API Defects Caught in Live Audit
- `GET /api/v1/models/diagnostics` returned HTTP `500`, leaving Settings stuck indefinitely on `"Loading diagnostics..."` with no error banner or retry button.
- `/favicon.ico` returned `404` (no geometric VAS favicon present).
- Anonymous boot fired redundant `401` calls to `/api/v1/auth/me` and `/api/v1/auth/refresh`.

## Reconstruction Direction
1. **Quiet intelligence. Visible capability. Precise execution.** — Neutral graphite foundation (`#0B0C0E` / `#111214` / `#17181B` / `#202126` / `#27292E`), `Inter` + `JetBrains Mono`, restrained `#9B8AFB` violet identity accent, custom dark scrollbars, and a minimal geometric VAS emblem (`favicon.svg`).
2. **Progressive Disclosure Navigation** — Primary (`Command Center`, `New`, `Quick Search ⌘K`, `Recent`), collapsible `Workspaces` (`Research`, `Developer`, `Automation`, `Personal`, `Analytics`), and collapsible `System` (`Agent Studio`, `Integrations`, `Memory`, `Trust & Approvals`, `Multimodal`, `Monitor`, `Models & Settings`).
3. **Zero Permanent Empty Sidebars** — Contextual Artifact & Execution Drawer opens only when a conversation/artifact is active or explicitly toggled, with zero duplicate orbs.
4. **Purpose-Built Workspaces** — Editorial Research Lab, IDE-inspired Developer Studio, spatial Automation canvas, clean Personal planner, notebook Analytics Studio, and high-density tabular management views.
5. **Real Oracle-Hosted Ollama Integration** — Backend-only OpenAI-compatible provider with dynamic `/v1/models` discovery, live connection test, latency measurement, conservative concurrency, and discreet model status in the top bar.


---

## AFTER Reconstruction Verification (Live Chrome QA)

Verified live at `http://127.0.0.1:5173/` against the FastAPI backend (`127.0.0.1:8000`) across Desktop (`1440×900`), Tablet (`768×1024`), and Mobile (`390×844`):

| Area | BEFORE Defect | AFTER Result |
| :--- | :--- | :--- |
| **Brand & Favicon** | Missing `/favicon.ico` (404), generic glowing purple orb on login | Minimal geometric `VasMark` + `/favicon.svg` (200 OK, zero 404s); dead-centered quiet graphite Sign-in card with collapsible local demo presets |
| **Navigation Shell** | 13 noisy items with `T4/T5/GW` badges; wasted 270px idle right rail with duplicate orb | Progressive-disclosure sidebar (`Workspaces` open, `System` collapsed until needed), Raycast-style `⌘K` command palette, zero track badges, right contextual drawer closed by default and orb-free |
| **Command Center** | Cramped composer, native scrollbars, clipped mobile prompt pills | Spacious `#0B0C0E` canvas, restrained radial-masked 3D fluid core, floating multiline composer, inline Markdown rendering, singular/plural trace counter, clean 2×2 (desktop/tablet) and 1-col (mobile) prompt cards |
| **Agent Studio** | Double bright Windows OS scrollbars, `[A]`/`React Flow` jargon | Single-scroll hairline-divided 42-role table with live backend `category_name` labels, contextual handoff graph, zero implementation jargon |
| **Models & Settings** | `/api/v1/models/diagnostics` returned HTTP 500 (`KeyError: 'openai_compatible'`) and stuck on `"Loading diagnostics..."` | `200 OK`; dedicated **Oracle — Self-hosted Ollama** section showing full endpoint `https://jarvis-ollama-in.duckdns.org/v1`, honest unconfigured/fallback status, model discovery, connection test, concurrency cap, and fallback provider table |
| **Research Lab** | Stacked single-column cards | 2-pane editorial report with humanized discrepancy alerts, clickable citations, and live right-hand Source Inspector |
| **Responsive & Scrollbars** | Clipped mobile textarea, bright white Windows scrollbars, off-center mobile close button | Custom thin dark `#27292E` scrollbars globally, zero horizontal overflow across `1440×900`, `768×1024`, and `390×844`, and top-aligned mobile drawer close button |
