import { create } from "zustand";
import { CoreState } from "../components/VasOrb";
import { UserSession } from "../lib/api";

export type AccentTheme = "violet" | "cyan" | "blue";

export interface ToolTraceItem {
  tool_name: string;
  outcome: string;
  duration_ms?: number;
  evidence_id?: string | null;
  redacted_args?: Record<string, unknown>;
  args?: Record<string, unknown>;
  output?: Record<string, unknown>;
  error?: string;
  approval_id?: string | null;
  verification_method?: string;
}

export interface ConversationTurn {
  id: string;
  role: "user" | "assistant";
  content: string;
  mode?: string;
  specialists?: string[];
  verification_status?: string;
  tool_traces?: ToolTraceItem[];
  artifacts?: Record<string, unknown>;
  provider?: string;
  model?: string;
  is_fixture?: boolean;
  degraded?: boolean;
  timestamp: string;
}

interface VasState {
  // Auth
  user: UserSession | null;
  authInitialized: boolean;
  signingOut: boolean;
  setUser: (user: UserSession | null) => void;
  setAuthInitialized: (initialized: boolean) => void;
  setSigningOut: (signingOut: boolean) => void;
  clearSession: () => void;

  // Authoritative Runtime / Core State (shared across Core, Timeline, Graph, Right Panel)
  coreState: CoreState;
  setCoreState: (state: CoreState) => void;
  activeMode: string | null;
  activeSpecialists: string[];
  verificationStatus: string | null;
  recentToolTraces: ToolTraceItem[];
  setExecutionTelemetry: (payload: {
    mode?: string | null;
    specialists?: string[];
    verificationStatus?: string | null;
    toolTraces?: ToolTraceItem[];
  }) => void;

  // Active Conversation
  activeRunId: string | null;
  setActiveRunId: (id: string | null) => void;
  conversationId: string | null;
  turns: ConversationTurn[];
  setConversation: (id: string | null, turns?: ConversationTurn[]) => void;
  appendTurn: (turn: ConversationTurn) => void;
  resetConversation: () => void;

  // Approvals & Connection
  pendingApprovalsCount: number;
  setPendingApprovalsCount: (count: number) => void;
  audioLevel: number;
  setAudioLevel: (level: number) => void;

  // Layout & Accessibility Preferences
  sidebarCollapsed: boolean;
  toggleSidebar: () => void;
  contextPanelOpen: boolean;
  toggleContextPanel: () => void;
  accent: AccentTheme;
  setAccent: (accent: AccentTheme) => void;
  reducedMotion: boolean;
  setReducedMotion: (v: boolean) => void;
  webglEnabled: boolean;
  setWebglEnabled: (v: boolean) => void;
}

const prefersReduced =
  typeof window !== "undefined" &&
  typeof window.matchMedia === "function" &&
  window.matchMedia("(prefers-reduced-motion: reduce)").matches;

export const useVasStore = create<VasState>((set) => ({
  user: null,
  authInitialized: false,
  signingOut: false,
  setUser: (user) => set({ user, signingOut: false }),
  setAuthInitialized: (authInitialized) => set({ authInitialized }),
  setSigningOut: (signingOut) => set({ signingOut }),
  clearSession: () =>
    set({
      user: null,
      activeRunId: null,
      conversationId: null,
      turns: [],
      coreState: "idle",
      activeMode: null,
      activeSpecialists: [],
      verificationStatus: null,
      recentToolTraces: [],
      pendingApprovalsCount: 0,
    }),

  coreState: "idle",
  setCoreState: (coreState) => set({ coreState }),
  activeMode: null,
  activeSpecialists: [],
  verificationStatus: null,
  recentToolTraces: [],
  setExecutionTelemetry: ({ mode, specialists, verificationStatus, toolTraces }) =>
    set((prev) => ({
      activeMode: mode !== undefined ? mode : prev.activeMode,
      activeSpecialists: specialists !== undefined ? specialists : prev.activeSpecialists,
      verificationStatus: verificationStatus !== undefined ? verificationStatus : prev.verificationStatus,
      recentToolTraces: toolTraces !== undefined ? toolTraces : prev.recentToolTraces,
    })),

  activeRunId: null,
  setActiveRunId: (activeRunId) => set({ activeRunId }),
  conversationId: null,
  turns: [],
  setConversation: (conversationId, turns) =>
    set((prev) => ({ conversationId, turns: turns ?? prev.turns })),
  appendTurn: (turn) => set((prev) => ({ turns: [...prev.turns, turn] })),
  resetConversation: () =>
    set({
      conversationId: null,
      turns: [],
      coreState: "idle",
      activeMode: null,
      activeSpecialists: [],
      verificationStatus: null,
      recentToolTraces: [],
    }),

  pendingApprovalsCount: 0,
  setPendingApprovalsCount: (pendingApprovalsCount) => set({ pendingApprovalsCount }),
  audioLevel: 0,
  setAudioLevel: (audioLevel) => set({ audioLevel }),

  sidebarCollapsed: false,
  toggleSidebar: () => set((s) => ({ sidebarCollapsed: !s.sidebarCollapsed })),
  contextPanelOpen: false,
  toggleContextPanel: () => set((s) => ({ contextPanelOpen: !s.contextPanelOpen })),
  accent: "violet",
  setAccent: (accent) => {
    if (typeof document !== "undefined") {
      document.documentElement.setAttribute("data-accent", accent);
    }
    set({ accent });
  },
  reducedMotion: prefersReduced,
  setReducedMotion: (reducedMotion) => set({ reducedMotion }),
  webglEnabled: true,
  setWebglEnabled: (webglEnabled) => set({ webglEnabled }),
}));
