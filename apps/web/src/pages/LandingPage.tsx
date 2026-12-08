import React, { Suspense, lazy, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ArrowRight, ArrowUpRight, Loader2, Menu, X } from "lucide-react";
import { api } from "../lib/api";
import { useVasStore } from "../stores/useVasStore";
import { VasMark } from "../components/brand/VasMark";
import { CoreState, VasOrb } from "../components/VasOrb";

const LazyCore = lazy(() =>
  import("../components/intelligence-core/VasIntelligenceCore").then((m) => ({
    default: m.VasIntelligenceCore,
  }))
);

const CORE_PREVIEW_STATES: Array<{ state: CoreState; label: string }> = [
  { state: "idle", label: "Ready" },
  { state: "planning", label: "Planning" },
  { state: "collaborating", label: "Collaborating" },
  { state: "executing_tools", label: "Executing" },
  { state: "verified", label: "Verified" },
];

const SHOWCASE_SCREENS = [
  {
    id: "command-center",
    label: "Command Center",
    route: "/app",
    src: "/showcase/command-center.png",
    alt: "VAS Command Center interface with the 3D intelligence core, goal composer, and workspace sidebar",
    caption:
      "A single conversational surface for any goal. VAS selects direct answers, specialist delegation, or multi-agent workflows automatically.",
  },
  {
    id: "agent-studio",
    label: "Agent Studio",
    route: "/app/agents",
    src: "/showcase/agent-studio.png",
    alt: "VAS Agent Studio displaying specialist roles and multi-agent collaboration",
    caption:
      "Inspect specialist roles, handoffs, and multi-agent collaboration across planning, domain execution, business automation, and review.",
  },
  {
    id: "execution-trace",
    label: "Execution Trace",
    route: "/app",
    src: "/showcase/execution-trace.png",
    alt: "VAS visible step-by-step execution trace showing tool calls and observed outputs",
    caption:
      "Every run records its planned steps, tool invocations, redacted inputs, timing, and verification status in a transparent trace.",
  },
  {
    id: "research-lab",
    label: "Research Lab",
    route: "/app/research",
    src: "/showcase/research-lab.png",
    alt: "VAS Research Lab workspace for source-grounded document synthesis",
    caption:
      "Synthesize uploaded documents and workspace sources with explicit provenance instead of ungrounded generation.",
  },
  {
    id: "models-settings",
    label: "Models & Settings",
    route: "/app/settings",
    src: "/showcase/models-settings.png",
    alt: "VAS Models and Settings workspace showing server-side inference routing and diagnostics",
    caption:
      "Server-side inference routing with live latency checks, model discovery, rate controls, and deterministic fallback.",
  },
] as const;

const WORKFLOW_STAGES = [
  {
    step: "01",
    title: "Goal",
    detail: "Describe an outcome in plain language — no manual bot picking or prompt routing.",
  },
  {
    step: "02",
    title: "Planning",
    detail: "VASBrain selects execution mode and produces an inspectable step plan.",
  },
  {
    step: "03",
    title: "Collaboration",
    detail: "The planner delegates subtasks to domain specialists and business automation.",
  },
  {
    step: "04",
    title: "Tool Execution",
    detail: "Agents invoke schema-validated tools with redacted traces and SSRF/SQL guards.",
  },
  {
    step: "05",
    title: "Review",
    detail: "A skeptical reviewer checks evidence, flags gaps, and triggers bounded replanning.",
  },
  {
    step: "06",
    title: "Verification",
    detail: "High-risk actions pause for single-use human approval; outcomes are receipted.",
  },
  {
    step: "07",
    title: "Result",
    detail: "A concise answer arrives alongside the complete plan, tool log, and artifacts.",
  },
] as const;

const CAPABILITIES = [
  {
    index: "01",
    title: "Multi-Agent Collaboration",
    description:
      "Planner, specialist domain workers, Business Automation sub-agent, and Reviewer coordinate over shared state with explicit handoffs and conflict checks.",
  },
  {
    index: "02",
    title: "Autonomous Task Execution",
    description:
      "Complex goals decompose into ordered steps with persistent status tracking, bounded error recovery, and saved run history.",
  },
  {
    index: "03",
    title: "Schema-Validated Tool Use",
    description:
      "Real tool execution across document retrieval, calculator, read-only SQL analytics, workspace inspection, and REST/MCP adapters.",
  },
  {
    index: "04",
    title: "Source-Grounded Research",
    description:
      "Upload documents or inspect workspace knowledge bases to produce structured comparisons tied back to source passages.",
  },
  {
    index: "05",
    title: "Developer & Data Workspaces",
    description:
      "Dedicated views for code inspection, dataset querying, chart visualization, and structured workflow runs inside one platform.",
  },
  {
    index: "06",
    title: "Scoped Personal Context",
    description:
      "User-confirmed memory entries and conversation history remain isolated per account and tenant, never shared across users.",
  },
] as const;

const SAFETY_GUARANTEES = [
  {
    label: "Deterministic Policy Boundary",
    body: "Authorization, risk classification, SSRF URL checks, and read-only SQL AST guards run in deterministic Python code. Models propose actions; they never grant permissions or downgrade risk.",
  },
  {
    label: "Single-Use Human Approvals",
    body: "Medium and high-risk actions pause execution and issue a durable approval request bound to a SHA-256 payload hash. Callers cannot bypass approval with client flags.",
  },
  {
    label: "Honest Evidence & Isolation",
    body: "Every tool call logs redacted arguments, duration, and an honest outcome status. Accounts, memories, and temporary guest demo sandboxes stay strictly isolated by tenant.",
  },
] as const;

export const LandingPage: React.FC = () => {
  const navigate = useNavigate();
  const { user, setUser, setSigningOut, reducedMotion, webglEnabled } = useVasStore();

  useEffect(() => {
    setSigningOut(false);
  }, [setSigningOut]);
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [heroCoreState, setHeroCoreState] = useState<CoreState>("idle");
  const [activeScreenId, setActiveScreenId] = useState<string>(SHOWCASE_SCREENS[0].id);
  const [demoLoading, setDemoLoading] = useState(false);
  const [demoError, setDemoError] = useState<string | null>(null);

  const activeScreen =
    SHOWCASE_SCREENS.find((s) => s.id === activeScreenId) || SHOWCASE_SCREENS[0];

  const handleTryDemo = async () => {
    setDemoError(null);
    setDemoLoading(true);
    try {
      const session = await api.startDemoSession();
      setUser(session);
      navigate("/app");
    } catch (err) {
      setDemoError(
        err instanceof Error
          ? err.message
          : "Unable to launch guest demonstration session."
      );
    } finally {
      setDemoLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-[#0B0C0E] text-[#F0F1F3] antialiased selection:bg-[#9B8AFB]/30 selection:text-[#F0F1F3]">
      {/* Restrained Sticky Header */}
      <header className="sticky top-0 z-40 border-b border-[#1A1C21] bg-[#0B0C0E]/90 backdrop-blur-md">
        <div className="mx-auto flex h-14 max-w-6xl items-center justify-between px-5 sm:px-8">
          <Link to="/" className="flex items-center gap-2.5">
            <VasMark size={24} />
            <span className="font-mono text-xs font-medium tracking-[0.28em] text-[#F0F1F3]">
              VAS
            </span>
          </Link>

          <nav aria-label="Primary" className="hidden items-center gap-7 text-[13px] text-[#8E939E] md:flex">
            <a href="#overview" className="transition-colors hover:text-[#F0F1F3]">
              Overview
            </a>
            <a href="#how-it-works" className="transition-colors hover:text-[#F0F1F3]">
              How It Works
            </a>
            <a href="#architecture" className="transition-colors hover:text-[#F0F1F3]">
              Architecture
            </a>
            <a href="#capabilities" className="transition-colors hover:text-[#F0F1F3]">
              Capabilities
            </a>
          </nav>

          <div className="hidden items-center gap-2.5 md:flex">
            {user ? (
              <Link
                to="/app"
                className="inline-flex items-center gap-1.5 rounded-md bg-[#F0F1F3] px-3.5 py-1.5 text-[13px] font-medium text-[#0B0C0E] transition-opacity hover:opacity-90"
              >
                <span>Open Workspace</span>
                <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
              </Link>
            ) : (
              <>
                <Link
                  to="/login"
                  className="rounded-md px-3 py-1.5 text-[13px] text-[#A0A4AD] transition-colors hover:text-[#F0F1F3]"
                >
                  Sign In
                </Link>
                <Link
                  to="/register"
                  className="inline-flex items-center gap-1.5 rounded-md bg-[#F0F1F3] px-3.5 py-1.5 text-[13px] font-medium text-[#0B0C0E] transition-opacity hover:opacity-90"
                >
                  <span>Get Started</span>
                </Link>
              </>
            )}
          </div>

          <button
            type="button"
            aria-label={mobileNavOpen ? "Close menu" : "Open menu"}
            onClick={() => setMobileNavOpen((v) => !v)}
            className="flex h-9 w-9 items-center justify-center rounded-md text-[#A0A4AD] hover:bg-[#17181B] hover:text-[#F0F1F3] md:hidden"
          >
            {mobileNavOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
          </button>
        </div>

        {/* Compact Mobile Nav Drawer */}
        {mobileNavOpen && (
          <div className="border-t border-[#1A1C21] bg-[#0E0F12] px-5 py-4 md:hidden">
            <div className="flex flex-col gap-3 text-sm text-[#A0A4AD]">
              <a href="#overview" onClick={() => setMobileNavOpen(false)} className="py-1 hover:text-[#F0F1F3]">
                Overview
              </a>
              <a href="#how-it-works" onClick={() => setMobileNavOpen(false)} className="py-1 hover:text-[#F0F1F3]">
                How It Works
              </a>
              <a href="#architecture" onClick={() => setMobileNavOpen(false)} className="py-1 hover:text-[#F0F1F3]">
                Architecture
              </a>
              <a href="#capabilities" onClick={() => setMobileNavOpen(false)} className="py-1 hover:text-[#F0F1F3]">
                Capabilities
              </a>
              <div className="mt-2 flex flex-col gap-2 border-t border-[#1D1F24] pt-3">
                {user ? (
                  <Link
                    to="/app"
                    onClick={() => setMobileNavOpen(false)}
                    className="rounded-md bg-[#F0F1F3] px-4 py-2 text-center text-xs font-medium text-[#0B0C0E]"
                  >
                    Open Workspace
                  </Link>
                ) : (
                  <>
                    <Link
                      to="/register"
                      onClick={() => setMobileNavOpen(false)}
                      className="rounded-md bg-[#F0F1F3] px-4 py-2 text-center text-xs font-medium text-[#0B0C0E]"
                    >
                      Get Started
                    </Link>
                    <Link
                      to="/login"
                      onClick={() => setMobileNavOpen(false)}
                      className="rounded-md border border-[#27292E] px-4 py-2 text-center text-xs text-[#F0F1F3]"
                    >
                      Sign In
                    </Link>
                  </>
                )}
              </div>
            </div>
          </div>
        )}
      </header>

      <main>
        {/* Hero Section: Asymmetric Editorial Composition */}
        <section className="mx-auto max-w-6xl px-5 pt-16 pb-20 sm:px-8 sm:pt-24 sm:pb-28">
          <div className="grid items-center gap-12 lg:grid-cols-[1.15fr_0.85fr] lg:gap-16">
            <div>
              <p className="font-mono text-[11px] tracking-[0.22em] text-[#7C818B] uppercase">
                Autonomous Multi-Agent Intelligence Platform
              </p>

              <h1 className="mt-5 text-[clamp(2.35rem,5vw,4rem)] font-medium leading-[1.06] tracking-[-0.035em] text-[#F0F1F3]">
                One intelligence.
                <br />
                Many capabilities.
              </h1>

              <p className="mt-6 max-w-xl text-[15px] leading-[1.65] text-[#A0A4AD] sm:text-base">
                VAS coordinates planning, specialist agents, schema-validated tools, and human approval checkpoints inside a single workspace. Give it a goal — inspect every step, tool observation, and verification receipt.
              </p>

              <div className="mt-8 flex flex-wrap items-center gap-3">
                <Link
                  to={user ? "/app" : "/register"}
                  className="inline-flex items-center gap-2 rounded-md bg-[#F0F1F3] px-4 py-2.5 text-[13px] font-medium text-[#0B0C0E] transition-opacity hover:opacity-90"
                >
                  <span>{user ? "Launch VAS" : "Get Started"}</span>
                  <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                </Link>

                <a
                  href="#how-it-works"
                  className="inline-flex items-center gap-1.5 rounded-md border border-[#27292E] bg-[#111214] px-4 py-2.5 text-[13px] text-[#D4D7DD] transition-colors hover:border-[#373A40] hover:bg-[#17181B] hover:text-[#F0F1F3]"
                >
                  <span>See How It Works</span>
                </a>

                <button
                  type="button"
                  disabled={demoLoading}
                  onClick={() => void handleTryDemo()}
                  className="inline-flex items-center gap-1.5 rounded-md px-3 py-2.5 text-[13px] text-[#A0A4AD] transition-colors hover:text-[#F0F1F3] disabled:opacity-50"
                >
                  {demoLoading ? (
                    <>
                      <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                      <span>Starting guest sandbox...</span>
                    </>
                  ) : (
                    <>
                      <span>Try Demo</span>
                      <ArrowUpRight className="h-3.5 w-3.5 text-[#9B8AFB]" aria-hidden="true" />
                    </>
                  )}
                </button>
              </div>

              {demoError && (
                <p role="alert" className="mt-3 text-xs text-[#E27D83]">
                  {demoError}
                </p>
              )}

              <div className="mt-10 grid max-w-lg grid-cols-3 gap-6 border-t border-[#1D1F24] pt-6">
                <div>
                  <div className="font-mono text-[11px] text-[#7C818B]">PRIMARY THEME</div>
                  <div className="mt-1 text-xs font-medium text-[#D4D7DD]">Multi-Agent Collaboration</div>
                </div>
                <div>
                  <div className="font-mono text-[11px] text-[#7C818B]">EXECUTION MODEL</div>
                  <div className="mt-1 text-xs font-medium text-[#D4D7DD]">Plan · Tools · Review</div>
                </div>
                <div>
                  <div className="font-mono text-[11px] text-[#7C818B]">GOVERNANCE</div>
                  <div className="mt-1 text-xs font-medium text-[#D4D7DD]">Human Approvals</div>
                </div>
              </div>
            </div>

            {/* Interactive Live Dual-Shell 3D Core */}
            <div className="flex flex-col items-center justify-center">
              <div className="flex h-[300px] w-full max-w-[340px] items-center justify-center sm:h-[340px]">
                <Suspense
                  fallback={
                    <VasOrb
                      state={heroCoreState}
                      size={260}
                      reducedMotion={reducedMotion}
                      showLabel
                    />
                  }
                >
                  <LazyCore
                    state={heroCoreState}
                    size={290}
                    reducedMotion={reducedMotion}
                    webglEnabled={webglEnabled}
                    showLabel
                  />
                </Suspense>
              </div>

              <div
                className="mt-3 flex flex-wrap items-center justify-center gap-1"
                role="group"
                aria-label="Preview VAS core runtime states"
              >
                {CORE_PREVIEW_STATES.map((item) => (
                  <button
                    key={item.state}
                    type="button"
                    onClick={() => setHeroCoreState(item.state)}
                    aria-pressed={heroCoreState === item.state}
                    className={`rounded px-2.5 py-1 font-mono text-[11px] transition-colors ${
                      heroCoreState === item.state
                        ? "bg-[#1A1B20] text-[#F0F1F3] ring-1 ring-inset ring-[#373A40]"
                        : "text-[#696E78] hover:text-[#A0A4AD]"
                    }`}
                  >
                    {item.label}
                  </button>
                ))}
              </div>
            </div>
          </div>
        </section>

        {/* Live Product Showcase */}
        <section id="overview" className="border-t border-[#1A1C21] py-20 sm:py-24">
          <div className="mx-auto max-w-6xl px-5 sm:px-8">
            <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
              <div>
                <p className="font-mono text-[11px] tracking-[0.2em] text-[#7C818B] uppercase">
                  Product Interface
                </p>
                <h2 className="mt-2.5 text-2xl font-medium tracking-[-0.025em] text-[#F0F1F3] sm:text-3xl">
                  Built for inspection, not black-box chat.
                </h2>
              </div>
              <p className="max-w-sm text-[13px] leading-relaxed text-[#7C818B]">
                Actual captures from the running VAS workspace — unified command center, specialist studio, execution traces, and server-side model routing.
              </p>
            </div>

            {/* Tab Selector */}
            <div
              role="tablist"
              aria-label="VAS workspace views"
              className="mt-8 flex flex-wrap gap-1 border-b border-[#1D1F24] pb-3"
            >
              {SHOWCASE_SCREENS.map((screen) => {
                const active = screen.id === activeScreen.id;
                return (
                  <button
                    key={screen.id}
                    type="button"
                    role="tab"
                    aria-selected={active}
                    onClick={() => setActiveScreenId(screen.id)}
                    className={`rounded-md px-3 py-1.5 text-xs transition-colors ${
                      active
                        ? "bg-[#17181B] text-[#F0F1F3] ring-1 ring-inset ring-[#2F3238]"
                        : "text-[#7C818B] hover:text-[#D4D7DD]"
                    }`}
                  >
                    {screen.label}
                  </button>
                );
              })}
            </div>

            {/* Framed Real Screenshot */}
            <div className="mt-6 overflow-hidden rounded-xl border border-[#23252B] bg-[#111214]">
              <div className="flex items-center justify-between border-b border-[#1D1F24] px-4 py-2.5">
                <div className="flex items-center gap-2">
                  <span className="h-2 w-2 rounded-full bg-[#2F3238]" />
                  <span className="h-2 w-2 rounded-full bg-[#2F3238]" />
                  <span className="h-2 w-2 rounded-full bg-[#2F3238]" />
                </div>
                <span className="font-mono text-[11px] text-[#696E78]">
                  vas · {activeScreen.route}
                </span>
                <span className="font-mono text-[11px] text-[#7C818B]">{activeScreen.label}</span>
              </div>
              <div className="bg-[#0B0C0E]">
                <img
                  key={activeScreen.id}
                  src={activeScreen.src}
                  alt={activeScreen.alt}
                  width={1440}
                  height={900}
                  loading="lazy"
                  decoding="async"
                  className="block max-h-[580px] w-full object-contain object-top"
                />
              </div>
              <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[#1D1F24] px-5 py-3.5">
                <p className="max-w-2xl text-xs leading-relaxed text-[#A0A4AD]">
                  {activeScreen.caption}
                </p>
                <button
                  type="button"
                  onClick={() => void handleTryDemo()}
                  disabled={demoLoading}
                  className="inline-flex items-center gap-1 font-mono text-[11px] text-[#D4D7DD] transition-colors hover:text-[#F0F1F3]"
                >
                  <span>Open in live sandbox</span>
                  <ArrowUpRight className="h-3.5 w-3.5 text-[#9B8AFB]" aria-hidden="true" />
                </button>
              </div>
            </div>
          </div>
        </section>

        {/* How VAS Works */}
        <section id="how-it-works" className="border-t border-[#1A1C21] py-20 sm:py-24">
          <div className="mx-auto max-w-6xl px-5 sm:px-8">
            <div className="max-w-2xl">
              <p className="font-mono text-[11px] tracking-[0.2em] text-[#7C818B] uppercase">
                Execution Lifecycle
              </p>
              <h2 className="mt-2.5 text-2xl font-medium tracking-[-0.025em] text-[#F0F1F3] sm:text-3xl">
                From plain-language goal to verified result.
              </h2>
              <p className="mt-3 text-sm leading-relaxed text-[#A0A4AD]">
                You stay in one conversation. Behind the scenes, VAS dynamically escalates from direct responses to multi-agent collaboration and durable workflow execution only when the task requires it.
              </p>
            </div>

            <ol className="mt-12 grid gap-px overflow-hidden rounded-lg border border-[#1D1F24] bg-[#1D1F24] sm:grid-cols-2 lg:grid-cols-7">
              {WORKFLOW_STAGES.map((stage) => (
                <li key={stage.step} className="flex flex-col justify-between bg-[#0E0F12] p-4 sm:p-5">
                  <div>
                    <span className="font-mono text-[11px] text-[#9B8AFB]">{stage.step}</span>
                    <h3 className="mt-2 text-sm font-medium text-[#F0F1F3]">{stage.title}</h3>
                  </div>
                  <p className="mt-3 text-xs leading-relaxed text-[#7C818B]">{stage.detail}</p>
                </li>
              ))}
            </ol>
          </div>
        </section>

        {/* Multi-Agent Architecture (Theme 3 Showcase) */}
        <section id="architecture" className="border-t border-[#1A1C21] py-20 sm:py-24">
          <div className="mx-auto max-w-6xl px-5 sm:px-8">
            <div className="grid gap-10 lg:grid-cols-[0.85fr_1.15fr] lg:items-start">
              <div>
                <p className="font-mono text-[11px] tracking-[0.2em] text-[#7C818B] uppercase">
                  Theme 03 · Multi-Agent Collaboration
                </p>
                <h2 className="mt-2.5 text-2xl font-medium tracking-[-0.025em] text-[#F0F1F3] sm:text-3xl">
                  Structured orchestration, separated from policy.
                </h2>
                <p className="mt-4 text-sm leading-relaxed text-[#A0A4AD]">
                  Every request enters through <code className="font-mono text-xs text-[#D4D7DD]">VASBrain</code>, which routes between direct answers, specialist execution, and multi-agent collaboration.
                </p>
                <p className="mt-3 text-sm leading-relaxed text-[#7C818B]">
                  Reasoning agents plan, execute domain tools, and critique outputs, while deterministic Python services enforce authentication, tenant isolation, risk classification, SSRF/SQL guards, and human approvals.
                </p>
              </div>

              {/* Crisp Technical Schematic */}
              <div className="rounded-xl border border-[#23252B] bg-[#111214] p-5 sm:p-6">
                <div className="flex items-center justify-between border-b border-[#1D1F24] pb-3 font-mono text-[11px] text-[#7C818B]">
                  <span>RUNTIME ARCHITECTURE</span>
                  <span>CORE ORCHESTRATION + SAFETY BOUNDARY</span>
                </div>

                <div className="mt-5 space-y-4">
                  {/* Layer 1: Coordinator */}
                  <div className="rounded-lg border border-[#27292E] bg-[#0B0C0E] p-4">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-mono text-xs font-medium text-[#F0F1F3]">
                        VASBrain Coordinator
                      </span>
                      <span className="font-mono text-[10px] text-[#9B8AFB]">
                        MODE SELECTION · DIRECT / AGENT / MULTI-AGENT / WORKFLOW
                      </span>
                    </div>
                    <p className="mt-1.5 text-xs text-[#7C818B]">
                      Interprets user intent, loads scoped context, and selects the minimal execution graph needed.
                    </p>
                  </div>

                  {/* Connector */}
                  <div className="flex justify-center">
                    <div className="h-4 w-px bg-[#2F3238]" aria-hidden="true" />
                  </div>

                  {/* Layer 2: Multi-Agent Collaboration */}
                  <div className="rounded-lg border border-[#2F3238] bg-[#0E0F12] p-4">
                    <div className="font-mono text-[10px] tracking-wider text-[#7C818B] uppercase">
                      Multi-Agent Collaboration Layer
                    </div>
                    <div className="mt-3 grid gap-2.5 sm:grid-cols-3">
                      <div className="rounded-md border border-[#23252B] bg-[#111214] p-3">
                        <div className="font-mono text-xs text-[#F0F1F3]">Planner</div>
                        <p className="mt-1 text-[11px] leading-relaxed text-[#7C818B]">
                          Decomposes goals into ordered subtasks and dependency graphs.
                        </p>
                      </div>
                      <div className="rounded-md border border-[#9B8AFB]/35 bg-[#111214] p-3">
                        <div className="font-mono text-xs text-[#F0F1F3]">Specialist Workers</div>
                        <p className="mt-1 text-[11px] leading-relaxed text-[#7C818B]">
                          Research, Developer, Analytics, Personal, and Business Automation sub-agent.
                        </p>
                      </div>
                      <div className="rounded-md border border-[#23252B] bg-[#111214] p-3">
                        <div className="font-mono text-xs text-[#F0F1F3]">Reviewer</div>
                        <p className="mt-1 text-[11px] leading-relaxed text-[#7C818B]">
                          Checks claims against tool outputs and requests bounded replanning.
                        </p>
                      </div>
                    </div>
                  </div>

                  {/* Connector */}
                  <div className="flex justify-center">
                    <div className="h-4 w-px bg-[#2F3238]" aria-hidden="true" />
                  </div>

                  {/* Layer 3: Deterministic Boundary */}
                  <div className="grid gap-2.5 sm:grid-cols-3">
                    <div className="rounded-md border border-[#23252B] bg-[#0B0C0E] p-3.5">
                      <div className="font-mono text-[11px] text-[#D4D7DD]">Tool Gateway</div>
                      <p className="mt-1 text-[11px] text-[#696E78]">
                        Typed JSON schemas, SSRF validation, read-only SQL AST enforcement.
                      </p>
                    </div>
                    <div className="rounded-md border border-[#23252B] bg-[#0B0C0E] p-3.5">
                      <div className="font-mono text-[11px] text-[#D4D7DD]">Policy & Approvals</div>
                      <p className="mt-1 text-[11px] text-[#696E78]">
                        Default-deny RBAC and single-use SHA-256 human approval gates.
                      </p>
                    </div>
                    <div className="rounded-md border border-[#23252B] bg-[#0B0C0E] p-3.5">
                      <div className="font-mono text-[11px] text-[#D4D7DD]">Evidence Store</div>
                      <p className="mt-1 text-[11px] text-[#696E78]">
                        Tenant-scoped audit logs, run traces, and hash-chained receipts.
                      </p>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* Capabilities Specification Index */}
        <section id="capabilities" className="border-t border-[#1A1C21] py-20 sm:py-24">
          <div className="mx-auto max-w-6xl px-5 sm:px-8">
            <div className="max-w-2xl">
              <p className="font-mono text-[11px] tracking-[0.2em] text-[#7C818B] uppercase">
                Capabilities
              </p>
              <h2 className="mt-2.5 text-2xl font-medium tracking-[-0.025em] text-[#F0F1F3] sm:text-3xl">
                Real modules running on one shared core.
              </h2>
            </div>

            <div className="mt-12 grid border-t border-[#1D1F24] md:grid-cols-2">
              {CAPABILITIES.map((cap, idx) => (
                <div
                  key={cap.index}
                  className={`border-b border-[#1D1F24] py-7 ${
                    idx % 2 === 0 ? "md:pr-10" : "md:border-l md:pl-10"
                  }`}
                >
                  <div className="flex items-baseline gap-3">
                    <span className="font-mono text-[11px] text-[#696E78]">{cap.index}</span>
                    <h3 className="text-[15px] font-medium text-[#F0F1F3]">{cap.title}</h3>
                  </div>
                  <p className="mt-2.5 pl-7 text-[13px] leading-relaxed text-[#8E939E]">
                    {cap.description}
                  </p>
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* Transparency & Safety */}
        <section className="border-t border-[#1A1C21] bg-[#0E0F12] py-20 sm:py-24">
          <div className="mx-auto max-w-6xl px-5 sm:px-8">
            <div className="max-w-2xl">
              <p className="font-mono text-[11px] tracking-[0.2em] text-[#7C818B] uppercase">
                Transparency & Safety
              </p>
              <h2 className="mt-2.5 text-2xl font-medium tracking-[-0.025em] text-[#F0F1F3] sm:text-3xl">
                Control stays deterministic.
              </h2>
            </div>

            <div className="mt-10 grid gap-8 border-t border-[#1D1F24] pt-8 md:grid-cols-3">
              {SAFETY_GUARANTEES.map((item) => (
                <div key={item.label}>
                  <h3 className="text-sm font-medium text-[#F0F1F3]">{item.label}</h3>
                  <p className="mt-2.5 text-[13px] leading-relaxed text-[#8E939E]">{item.body}</p>
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* Final CTA */}
        <section className="border-t border-[#1A1C21] py-20 sm:py-24">
          <div className="mx-auto max-w-6xl px-5 sm:px-8">
            <div className="flex flex-col justify-between gap-8 lg:flex-row lg:items-end">
              <div className="max-w-xl">
                <h2 className="text-2xl font-medium tracking-[-0.025em] text-[#F0F1F3] sm:text-[34px] sm:leading-[1.12]">
                  Give VAS a goal. See how it gets there.
                </h2>
                <p className="mt-3 text-sm leading-relaxed text-[#8E939E]">
                  Create a private workspace in seconds or explore immediately in an isolated guest demonstration sandbox.
                </p>
              </div>

              <div className="flex flex-wrap items-center gap-3">
                <Link
                  to={user ? "/app" : "/register"}
                  className="inline-flex items-center gap-2 rounded-md bg-[#F0F1F3] px-4 py-2.5 text-[13px] font-medium text-[#0B0C0E] transition-opacity hover:opacity-90"
                >
                  <span>{user ? "Open Workspace" : "Launch VAS"}</span>
                  <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                </Link>

                {!user && (
                  <Link
                    to="/login"
                    className="rounded-md border border-[#27292E] bg-[#111214] px-4 py-2.5 text-[13px] text-[#D4D7DD] transition-colors hover:border-[#373A40] hover:text-[#F0F1F3]"
                  >
                    Sign In
                  </Link>
                )}

                <button
                  type="button"
                  disabled={demoLoading}
                  onClick={() => void handleTryDemo()}
                  className="rounded-md border border-[#27292E] px-4 py-2.5 text-[13px] text-[#A0A4AD] transition-colors hover:border-[#373A40] hover:text-[#F0F1F3] disabled:opacity-50"
                >
                  {demoLoading ? "Starting sandbox..." : "Try Demo"}
                </button>
              </div>
            </div>
          </div>
        </section>
      </main>

      {/* Minimal Footer */}
      <footer className="border-t border-[#1A1C21] py-8">
        <div className="mx-auto flex max-w-6xl flex-col justify-between gap-4 px-5 text-xs text-[#696E78] sm:flex-row sm:items-center sm:px-8">
          <div className="flex items-center gap-2.5">
            <VasMark size={18} />
            <span className="font-mono text-[11px] tracking-[0.22em] text-[#A0A4AD]">VAS</span>
            <span className="text-[#373A40]">·</span>
            <span>AI Agents Hackathon · Theme 3: Multi-Agent Collaboration</span>
          </div>

          <div className="flex items-center gap-5">
            <a href="#overview" className="transition-colors hover:text-[#D4D7DD]">
              Overview
            </a>
            <a href="#architecture" className="transition-colors hover:text-[#D4D7DD]">
              Architecture
            </a>
            <Link to="/login" className="transition-colors hover:text-[#D4D7DD]">
              Sign In
            </Link>
            <Link to="/register" className="transition-colors hover:text-[#D4D7DD]">
              Register
            </Link>
          </div>
        </div>
      </footer>
    </div>
  );
};

export default LandingPage;
