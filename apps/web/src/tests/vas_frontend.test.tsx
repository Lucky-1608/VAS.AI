import React from "react";
import { describe, expect, it, beforeEach, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { VasIntelligenceCore } from "../components/intelligence-core/VasIntelligenceCore";
import { StatusPill } from "../components/ui/Primitives";
import { getSafeRedirectPath } from "../lib/api";
import { useVasStore } from "../stores/useVasStore";
import { AppContent } from "../App";
import { LoginPage } from "../pages/LoginPage";
import { RegisterPage } from "../pages/RegisterPage";
import { LandingPage } from "../pages/LandingPage";
import { SettingsPage } from "../workspaces/settings/SettingsPage";

beforeEach(() => {
  useVasStore.setState({
    user: null,
    authInitialized: true,
    coreState: "idle",
    activeMode: null,
    activeSpecialists: [],
    verificationStatus: null,
    recentToolTraces: [],
    activeRunId: null,
    conversationId: null,
    turns: [],
    pendingApprovalsCount: 0,
    contextPanelOpen: false,
    reducedMotion: true,
    webglEnabled: false,
  });
});

describe("VAS Intelligence Core & Accessibility Fallback", () => {
  it("renders lightweight accessible fallback when reducedMotion is enabled", () => {
    render(<VasIntelligenceCore state="awaiting_approval" reducedMotion={true} webglEnabled={true} />);
    expect(screen.getByTestId("vas-core-fallback")).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveAttribute("aria-label", expect.stringMatching(/Awaiting Approval/i));
  });

  it("renders fallback cleanly when WebGL is disabled", () => {
    render(<VasIntelligenceCore state="collaborating" reducedMotion={false} webglEnabled={false} />);
    expect(screen.getByTestId("vas-core-fallback")).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveAttribute("aria-label", expect.stringMatching(/Collaborating/i));
  });
});

describe("VAS Store, Redirect Security & Design System", () => {
  it("tracks execution telemetry, accent attribute, and resets cleanly", () => {
    useVasStore.getState().setAccent("cyan");
    expect(document.documentElement.getAttribute("data-accent")).toBe("cyan");

    useVasStore.getState().setExecutionTelemetry({
      mode: "multi_agent",
      specialists: ["planner", "specialist", "reviewer"],
      verificationStatus: "verified",
      toolTraces: [{ tool_name: "safe_calculator", outcome: "verified", duration_ms: 4 }],
    });
    expect(useVasStore.getState().activeSpecialists).toHaveLength(3);

    useVasStore.getState().resetConversation();
    expect(useVasStore.getState().activeSpecialists).toHaveLength(0);
    expect(useVasStore.getState().coreState).toBe("idle");
  });

  it("prevents open redirects and only allows safe /app destinations", () => {
    expect(getSafeRedirectPath("/app/research")).toBe("/app/research");
    expect(getSafeRedirectPath("/app/agents?tab=runs")).toBe("/app/agents?tab=runs");
    expect(getSafeRedirectPath("https://evil.example/phish")).toBe("/app");
    expect(getSafeRedirectPath("//evil.example/app")).toBe("/app");
    expect(getSafeRedirectPath("/login")).toBe("/app");
    expect(getSafeRedirectPath("javascript:alert(1)")).toBe("/app");
  });

  it("renders humanized StatusPill semantic indicators", () => {
    render(
      <div>
        <StatusPill value="verified" />
        <StatusPill value="awaiting_approval" />
        <StatusPill value="mode:direct" />
      </div>
    );
    expect(screen.getByText("Verified")).toBeInTheDocument();
    expect(screen.getByText("Awaiting approval")).toBeInTheDocument();
    expect(screen.getByText("Direct")).toBeInTheDocument();
  });
});

describe("Public Landing Page, Auth Pages & Protected Routes", () => {
  it("renders public LandingPage at / without requiring authentication", async () => {
    render(
      <MemoryRouter initialEntries={["/"]}>
        <LandingPage />
      </MemoryRouter>
    );

    expect(screen.getByRole("heading", { name: /One intelligence\./i })).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: /Get Started/i }).length).toBeGreaterThan(0);
    expect(screen.getAllByRole("link", { name: /Sign In/i }).length).toBeGreaterThan(0);
    expect(screen.getAllByRole("button", { name: /Try Demo/i }).length).toBeGreaterThan(0);
    // Product demonstration tabs show real screenshots
    fireEvent.click(screen.getByRole("tab", { name: "Agent Studio" }));
    expect(screen.getByAltText(/VAS Agent Studio/i)).toBeInTheDocument();
  });

  it("redirects unauthenticated visitors from /app to /login with safe next param", async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter initialEntries={["/app/research"]}>
          <AppContent />
        </MemoryRouter>
      </QueryClientProvider>
    );

    expect(await screen.findByRole("heading", { name: /Sign in to VAS/i })).toBeInTheDocument();
  });

  it("validates LoginPage inputs and toggles password visibility", async () => {
    render(
      <MemoryRouter initialEntries={["/login?expired=1"]}>
        <LoginPage />
      </MemoryRouter>
    );

    expect(screen.getByText(/Your session expired/i)).toBeInTheDocument();
    const passwordInput = screen.getByLabelText("Password");
    expect(passwordInput).toHaveAttribute("type", "password");
    fireEvent.click(screen.getByRole("button", { name: /Show password/i }));
    expect(passwordInput).toHaveAttribute("type", "text");

    fireEvent.click(screen.getByRole("button", { name: /^Sign In$/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/valid email/i);
  });

  it("validates RegisterPage password length and mismatch cleanly", async () => {
    render(
      <MemoryRouter initialEntries={["/register"]}>
        <RegisterPage />
      </MemoryRouter>
    );

    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Jordan" } });
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "jordan@example.com" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "StrongPass123!" } });
    fireEvent.change(screen.getByLabelText("Confirm password"), { target: { value: "Mismatch123!" } });
    fireEvent.click(screen.getByRole("button", { name: /Create Account/i }));

    expect(await screen.findByRole("alert")).toHaveTextContent(/do not match/i);
  });

  it("renders progressive-disclosure AppShell under /app with Account Menu and excludes Theme 8", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation((url: string) => {
        if (String(url).includes("/api/v1/models/diagnostics")) {
          return Promise.resolve({
            ok: true,
            status: 200,
            headers: new Headers({ "Content-Type": "application/json" }),
            text: async () =>
              JSON.stringify({
                active_provider: "fake",
                status_label: "Fallback fixture active",
                providers: [],
              }),
          });
        }
        return Promise.resolve({
          ok: true,
          status: 200,
          headers: new Headers({ "Content-Type": "application/json" }),
          text: async () => "[]",
        });
      })
    );

    useVasStore.setState({
      user: {
        id: "u1",
        tenant_id: "t1",
        tenant_slug: "demo-alpha",
        email: "admin@demo.local",
        display_name: "Aria Admin",
        role: "admin",
        timezone: "UTC",
        proactive_enabled: true,
        memory_enabled: true,
        is_guest: false,
      },
      authInitialized: true,
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter initialEntries={["/app"]}>
          <AppContent />
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByRole("navigation", { name: "VAS Workspaces" })).toBeInTheDocument();
    });

    // Right contextual drawer is closed by default when idle
    expect(screen.queryByLabelText("Contextual Intelligence Panel")).not.toBeInTheDocument();
    fireEvent.click(screen.getAllByRole("button", { name: /Show contextual panel/i })[0]);
    expect(screen.getByLabelText("Contextual Intelligence Panel")).toBeInTheDocument();

    // Primary workspaces & Conversations under System
    expect(screen.getByText("Home")).toBeInTheDocument();
    expect(screen.getByText("Research")).toBeInTheDocument();
    expect(screen.getByText("Developer")).toBeInTheDocument();
    expect(screen.getByText("Conversations")).toBeInTheDocument();
    expect(screen.queryByText("Automation")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /System/i }));
    expect(screen.getByText("Agent Studio")).toBeInTheDocument();
    expect(screen.getByText("Automation")).toBeInTheDocument();
    expect(screen.getByText("Trust & Approvals")).toBeInTheDocument();
    expect(screen.getByText("Models & Settings")).toBeInTheDocument();

    // Compact Account Menu with Sign out
    fireEvent.click(screen.getByRole("button", { name: /Account menu/i }));
    expect(screen.getByRole("menuitem", { name: /Sign out/i })).toBeInTheDocument();

    // Explicitly excluded Theme 8 must NOT be present in VAS
    expect(screen.queryByText(/Customer Operations/i)).not.toBeInTheDocument();

    vi.unstubAllGlobals();
  });

  it("renders Account Profile and Oracle provider management in SettingsPage", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        status: 200,
        headers: new Headers({ "Content-Type": "application/json" }),
        text: async () =>
          JSON.stringify({
            primary_provider: "oracle_ollama",
            fallback_enabled: true,
            active_provider: "fake",
            status_label: "Fallback fixture active",
            provider_order: ["oracle_ollama", "ollama", "fake"],
            rpm_cap: 20,
            providers: [
              {
                name: "oracle_ollama",
                display_name: "Oracle — Self-hosted Ollama",
                model: "",
                enabled: false,
                healthy: false,
                is_local: false,
                is_fixture: false,
                circuit_state: "closed",
                blocker_reason: "Set ORACLE_OLLAMA_API_KEY in backend environment.",
                requests_last_minute: 0,
                rpm_cap: 20,
                endpoint_display: "https://jarvis-ollama-in.duckdns.org/v1",
                discovered_models: [],
                last_latency_ms: null,
                last_connected_at: null,
                max_concurrency: 1,
              },
            ],
            recent_usage: [],
          }),
      })
    );

    useVasStore.setState({
      user: {
        id: "u1",
        tenant_id: "t1",
        tenant_slug: "demo-alpha",
        email: "admin@demo.local",
        display_name: "Aria Admin",
        role: "admin",
        timezone: "UTC",
        proactive_enabled: true,
        memory_enabled: true,
        is_guest: false,
      },
      authInitialized: true,
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter>
          <SettingsPage />
        </MemoryRouter>
      </QueryClientProvider>
    );

    expect(screen.getByText("Account Profile")).toBeInTheDocument();
    expect(await screen.findByText("Oracle — Self-hosted Ollama")).toBeInTheDocument();
    expect(await screen.findByText("https://jarvis-ollama-in.duckdns.org/v1")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Test connection/i })).toBeInTheDocument();

    vi.unstubAllGlobals();
  });
});
