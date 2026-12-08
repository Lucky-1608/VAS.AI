# VAS Design System — Quiet Intelligence

## 1. Philosophy
**Quiet intelligence. Visible capability. Precise execution.**

VAS is designed as a refined, professional intelligence workspace inspired by Linear, Raycast, Apple, and Vercel. Visual effects exist strictly to communicate real execution state—never as decorative chrome, marketing filler, or fake telemetry.

## 2. Color Tokens
All surfaces are derived from deep neutral graphite tones (`apps/web/src/index.css`) with WCAG 2.2 AA contrast.

| Role | Hex | Usage |
| :--- | :--- | :--- |
| Canvas | `#0B0C0E` | Primary page canvas, code editors, inputs |
| Surface 1 | `#111214` | Primary sidebar, panels, modal containers |
| Surface 2 | `#17181B` | Elevated hover states, composer bar, table headers |
| Surface 3 | `#202126` | Active navigation items, selected tabs |
| Border Subtle | `#27292E` | 1px hairline dividers and container borders |
| Border Active | `#373A40` | Interactive focus, active panel framing |
| Text Primary | `#F0F1F3` | Primary content, headings, active labels |
| Text Secondary | `#A0A4AD` | Body prose, metadata, inactive navigation |
| Text Muted | `#696E78` | Timestamps, secondary captions, subtle hints |
| Accent Primary | `#9B8AFB` | Intelligence focus, active core highlights, user focus |
| Accent Info | `#81B4E8` | Code references, informational telemetry |
| Semantic Success | `#70C69B` | Verified results, healthy provider connections |
| Semantic Warning | `#E1B36A` | Pending human approvals, policy gates, discrepancies |
| Semantic Error | `#E27D83` | Blocked actions, failed checks, destructive actions |

## 3. Typography
- **UI & Editorial Body**: `Inter`, system sans-serif. Sentence-case headings (`18px` page titles, `13px` panel titles, `14px` conversational prose with `1.6` line height).
- **Technical & Telemetry**: `JetBrains Mono` for SQL, commit SHAs, latency timings, tool names, model IDs, and hashes.
- **Brand Wordmark Only**: `Space Grotesk` restricted exclusively to the `VAS` wordmark alongside `VasMark`.

## 4. Brand Mark & Intelligence Core
- **`VasMark`** (`apps/web/src/components/brand/VasMark.tsx` & `apps/web/public/favicon.svg`): Minimal geometric V-prism SVG emblem with crisp architectural geometry used in the sidebar, login header, and browser tab favicon.
- **`VasIntelligenceCore`** (`apps/web/src/components/intelligence-core/VasIntelligenceCore.tsx`): An asymmetric dark-glass procedural entity with subtle studio key-lighting and organic fluid vertex motion that responds to real runtime states (`idle`, `listening`, `understanding`, `planning`, `executing_tools`, `collaborating`, `awaiting_approval`, `completed`, `error`). Automatically switches to an accessible lightweight SVG fallback when `prefers-reduced-motion` is enabled or WebGL is disabled. Never duplicated inside the right contextual drawer.

## 5. Layout & Progressive Disclosure
- **Left Navigation (`240px`)**: `VasMark` + `VAS` wordmark, primary `New conversation` action, `Search... (⌘K)` command palette trigger, `Command Center`, collapsible `Workspaces` (`Research`, `Developer`, `Automation`, `Personal`, `Analytics`), and collapsible `System` (`Agent Studio`, `Integrations`, `Memory`, `Trust & Approvals`, `Multimodal`, `System Monitor`, `Models & Settings`).
- **Top Bar (`48px`)**: Minimal active workspace header, live **Model Status Pill** reflecting real `/api/v1/models/diagnostics` health, pending approval alert when non-zero, and a responsive toggle for the contextual drawer.
- **Contextual Drawer**: Closed by default when idle so the primary canvas stays spacious and uncluttered. Opens on demand across desktop, tablet, and mobile viewports.
- **Command Palette (`⌘K` / `Ctrl+K`)**: Raycast-style keyboard-navigable overlay to jump to any workspace, start a new conversation, or inspect model diagnostics.

## 6. Anti-Patterns Explicitly Prohibited
- Purple gradient SaaS backgrounds or gradient headings
- Unstyled bright OS scrollbars (custom thin `#27292E` dark scrollbars enforced globally)
- Internal track/implementation badges (`T4`, `T5`, `GW`, `React Flow`, API paths) in user-facing copy
- Duplicate ambient orbs or fake/hardcoded live latency metrics
- Nested double-scrollbars inside tables or registries
