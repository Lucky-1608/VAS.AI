import React, { Suspense, lazy, useEffect } from "react";
import { BrowserRouter, Navigate, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { QueryClient, QueryClientProvider, useQueryClient } from "@tanstack/react-query";
import { api } from "./lib/api";
import { useVasStore } from "./stores/useVasStore";
import { AppShell } from "./components/layout/AppShell";
import { VasMark } from "./components/brand/VasMark";
import { WorkspaceSkeleton } from "./components/ui/Primitives";

// Public routes — independently code-split from heavy app workspaces
const LandingPage = lazy(() => import("./pages/LandingPage"));
const LoginPage = lazy(() => import("./pages/LoginPage"));
const RegisterPage = lazy(() => import("./pages/RegisterPage"));

// Protected workspace routes — lazy-loaded on demand
const CommandCenterPage = lazy(() => import("./workspaces/command-center/CommandCenterPage"));
const AgentStudioPage = lazy(() => import("./workspaces/agent-studio/AgentStudioPage"));
const AutomationStudioPage = lazy(() => import("./workspaces/automation-studio/AutomationStudioPage"));
const DeveloperStudioPage = lazy(() => import("./workspaces/developer-studio/DeveloperStudioPage"));
const MemoryManagerPage = lazy(() => import("./workspaces/memory/MemoryManagerPage"));
const SystemMonitorPage = lazy(() => import("./workspaces/monitoring/SystemMonitorPage"));
const SettingsPage = lazy(() => import("./workspaces/settings/SettingsPage"));

const IntegrationHubBridge = lazy(async () => {
  const m = await import("./workspaces/CoreWorkspaces");
  return {
    default: () => {
      const qc = useQueryClient();
      const { setCoreState, reducedMotion } = useVasStore();
      return (
        <m.IntegrationHubWorkspace
          onCoreState={setCoreState}
          onRefreshApprovals={() => void qc.invalidateQueries({ queryKey: ["approvals"] })}
          reducedMotion={reducedMotion}
        />
      );
    },
  };
});

const TrustCenterBridge = lazy(async () => {
  const m = await import("./workspaces/CoreWorkspaces");
  return {
    default: () => {
      const qc = useQueryClient();
      const { setCoreState, reducedMotion } = useVasStore();
      return (
        <m.TrustCenterWorkspace
          onCoreState={setCoreState}
          onRefreshApprovals={() => void qc.invalidateQueries({ queryKey: ["approvals"] })}
          reducedMotion={reducedMotion}
        />
      );
    },
  };
});

const ResearchLabBridge = lazy(async () => {
  const m = await import("./workspaces/DomainWorkspacesA");
  return {
    default: () => {
      const qc = useQueryClient();
      const { setCoreState } = useVasStore();
      return (
        <m.ResearchLabWorkspace
          onCoreState={setCoreState}
          onRefreshApprovals={() => void qc.invalidateQueries({ queryKey: ["approvals"] })}
        />
      );
    },
  };
});

const PersonalBridge = lazy(async () => {
  const m = await import("./workspaces/DomainWorkspacesA");
  return {
    default: () => {
      const qc = useQueryClient();
      const { setCoreState } = useVasStore();
      return (
        <m.PersonalWorkspace
          onCoreState={setCoreState}
          onRefreshApprovals={() => void qc.invalidateQueries({ queryKey: ["approvals"] })}
        />
      );
    },
  };
});

const AnalyticsBridge = lazy(async () => {
  const m = await import("./workspaces/DomainWorkspacesB");
  return {
    default: () => {
      const qc = useQueryClient();
      const { user, setCoreState } = useVasStore();
      if (!user) return null;
      return (
        <m.AnalyticsStudioWorkspace
          user={user}
          onCoreState={setCoreState}
          onRefreshApprovals={() => void qc.invalidateQueries({ queryKey: ["approvals"] })}
        />
      );
    },
  };
});

const MultimodalBridge = lazy(async () => {
  const m = await import("./workspaces/DomainWorkspacesB");
  return {
    default: () => {
      const qc = useQueryClient();
      const { user, setCoreState } = useVasStore();
      if (!user) return null;
      return (
        <m.MultimodalWorkspace
          user={user}
          onCoreState={setCoreState}
          onRefreshApprovals={() => void qc.invalidateQueries({ queryKey: ["approvals"] })}
        />
      );
    },
  };
});

const queryClient = new QueryClient({
  defaultOptions: {
    queries: { retry: 1, staleTime: 5000 },
  },
});

const PageLoader: React.FC = () => (
  <div className="flex min-h-screen items-center justify-center bg-[#0B0C0E] p-6">
    <div className="flex items-center gap-2.5 text-xs text-[#A0A4AD]">
      <VasMark size={20} />
      <span className="font-mono tracking-[0.2em] uppercase">VAS</span>
    </div>
  </div>
);

const RequireAuth: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const location = useLocation();
  const user = useVasStore((s) => s.user);
  const authInitialized = useVasStore((s) => s.authInitialized);
  const signingOut = useVasStore((s) => s.signingOut);

  if (!authInitialized) {
    return <PageLoader />;
  }

  if (!user) {
    if (signingOut) {
      return <Navigate to="/" replace />;
    }
    const intended = `${location.pathname}${location.search}${location.hash}`;
    const loginUrl =
      intended && intended !== "/app"
        ? `/login?next=${encodeURIComponent(intended)}`
        : "/login";
    return <Navigate to={loginUrl} replace />;
  }

  return <>{children}</>;
};

const LEGACY_WORKSPACE_PATHS = [
  "agents",
  "research",
  "developer",
  "automation",
  "personal",
  "analytics",
  "integrations",
  "multimodal",
  "memory",
  "trust",
  "monitor",
  "settings",
  "conversations",
] as const;

export const AppContent: React.FC = () => {
  const location = useLocation();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const user = useVasStore((s) => s.user);
  const authInitialized = useVasStore((s) => s.authInitialized);
  const setUser = useVasStore((s) => s.setUser);
  const setAuthInitialized = useVasStore((s) => s.setAuthInitialized);
  const clearSession = useVasStore((s) => s.clearSession);

  // Restore active HTTP-only cookie session once on mount without blocking the public landing page
  useEffect(() => {
    if (authInitialized) return;
    if (user) {
      setAuthInitialized(true);
      return;
    }
    let active = true;
    void api.restoreSession().then((session) => {
      if (!active) return;
      if (session) {
        setUser(session);
      }
      setAuthInitialized(true);
    });
    return () => {
      active = false;
    };
  }, [authInitialized, user, setUser, setAuthInitialized]);

  // Handle mid-session expiry gracefully when inside protected routes
  useEffect(() => {
    api.setSessionExpiredListener(() => {
      qc.clear();
      clearSession();
      if (location.pathname.startsWith("/app")) {
        const intended = `${location.pathname}${location.search}${location.hash}`;
        navigate(`/login?expired=1&next=${encodeURIComponent(intended)}`, { replace: true });
      }
    });
    return () => {
      api.setSessionExpiredListener(null);
    };
  }, [qc, clearSession, navigate, location.pathname, location.search, location.hash]);

  return (
    <Routes>
      {/* Public Landing & Auth Routes */}
      <Route
        path="/"
        element={
          <Suspense fallback={<PageLoader />}>
            <LandingPage />
          </Suspense>
        }
      />
      <Route
        path="/login"
        element={
          <Suspense fallback={<PageLoader />}>
            <LoginPage />
          </Suspense>
        }
      />
      <Route
        path="/register"
        element={
          <Suspense fallback={<PageLoader />}>
            <RegisterPage />
          </Suspense>
        }
      />

      {/* Protected VAS Application Routes */}
      <Route
        path="/app"
        element={
          <RequireAuth>
            <AppShell />
          </RequireAuth>
        }
      >
        <Route index element={<Suspense fallback={<WorkspaceSkeleton />}><CommandCenterPage /></Suspense>} />
        <Route path="conversations" element={<Suspense fallback={<WorkspaceSkeleton />}><CommandCenterPage /></Suspense>} />
        <Route path="agents" element={<Suspense fallback={<WorkspaceSkeleton />}><AgentStudioPage /></Suspense>} />
        <Route path="research" element={<Suspense fallback={<WorkspaceSkeleton />}><ResearchLabBridge /></Suspense>} />
        <Route path="developer" element={<Suspense fallback={<WorkspaceSkeleton />}><DeveloperStudioPage /></Suspense>} />
        <Route path="automation" element={<Suspense fallback={<WorkspaceSkeleton />}><AutomationStudioPage /></Suspense>} />
        <Route path="personal" element={<Suspense fallback={<WorkspaceSkeleton />}><PersonalBridge /></Suspense>} />
        <Route path="analytics" element={<Suspense fallback={<WorkspaceSkeleton />}><AnalyticsBridge /></Suspense>} />
        <Route path="integrations" element={<Suspense fallback={<WorkspaceSkeleton />}><IntegrationHubBridge /></Suspense>} />
        <Route path="multimodal" element={<Suspense fallback={<WorkspaceSkeleton />}><MultimodalBridge /></Suspense>} />
        <Route path="memory" element={<Suspense fallback={<WorkspaceSkeleton />}><MemoryManagerPage /></Suspense>} />
        <Route path="trust" element={<Suspense fallback={<WorkspaceSkeleton />}><TrustCenterBridge /></Suspense>} />
        <Route path="monitor" element={<Suspense fallback={<WorkspaceSkeleton />}><SystemMonitorPage /></Suspense>} />
        <Route path="settings" element={<Suspense fallback={<WorkspaceSkeleton />}><SettingsPage /></Suspense>} />
        <Route path="*" element={<Navigate to="/app" replace />} />
      </Route>

      {/* Compatibility redirects from legacy top-level workspace routes */}
      {LEGACY_WORKSPACE_PATHS.map((segment) => (
        <Route
          key={segment}
          path={`/${segment}`}
          element={<Navigate to={`/app/${segment}`} replace />}
        />
      ))}

      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
};

export const App: React.FC = () => (
  <QueryClientProvider client={queryClient}>
    <BrowserRouter>
      <AppContent />
    </BrowserRouter>
  </QueryClientProvider>
);

export default App;
