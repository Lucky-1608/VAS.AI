import React, { useEffect, useRef, useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  BarChart3,
  BookOpen,
  Bot,
  Brain,
  Briefcase,
  ChevronRight,
  ChevronsUpDown,
  Code2,
  Command,
  ExternalLink,
  Home,
  LogOut,
  Menu,
  MessageSquare,
  Mic,
  PanelLeftClose,
  PanelLeftOpen,
  PanelRightClose,
  PanelRightOpen,
  Plus,
  Search,
  Settings,
  ShieldCheck,
  User as UserIcon,
  UserPlus,
  Wrench,
  X,
} from "lucide-react";
import { api } from "../../lib/api";
import { useVasStore } from "../../stores/useVasStore";
import { VasMark } from "../brand/VasMark";
import { ErrorBoundary } from "../ErrorBoundary";
import { StatusPill } from "../ui/Primitives";

export const WORKSPACE_ROUTES = [
  { to: "/app/research", label: "Research", icon: BookOpen },
  { to: "/app/developer", label: "Developer", icon: Code2 },
  { to: "/app/personal", label: "Personal", icon: UserIcon },
  { to: "/app/analytics", label: "Analytics", icon: BarChart3 },
];

export const SYSTEM_ROUTES = [
  { to: "/app/agents", label: "Agent Studio", icon: Bot },
  { to: "/app/automation", label: "Automation", icon: Briefcase },
  { to: "/app/integrations", label: "Integrations", icon: Wrench },
  { to: "/app/memory", label: "Memory", icon: Brain, hideForGuest: true },
  { to: "/app/trust", label: "Trust & Approvals", icon: ShieldCheck },
  { to: "/app/multimodal", label: "Multimodal", icon: Mic },
  { to: "/app/monitor", label: "System Monitor", icon: Activity },
  { to: "/app/settings", label: "Models & Settings", icon: Settings },
];

export const ALL_ROUTES = [
  { to: "/app", label: "Home", icon: Home },
  ...WORKSPACE_ROUTES,
  ...SYSTEM_ROUTES,
];

function getInitials(name: string | undefined, email: string | undefined): string {
  const source = (name || email || "U").trim();
  const parts = source.split(/\s+/).filter(Boolean);
  if (parts.length >= 2) {
    return `${parts[0][0]}${parts[1][0]}`.toUpperCase();
  }
  return source.slice(0, 2).toUpperCase();
}

export const AppShell: React.FC = () => {
  const location = useLocation();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [workspacesOpen, setWorkspacesOpen] = useState(true);
  const [systemOpen, setSystemOpen] = useState(() =>
    SYSTEM_ROUTES.some((r) => location.pathname.startsWith(r.to))
  );
  const [conversationsOpen, setConversationsOpen] = useState(true);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [paletteQuery, setPaletteQuery] = useState("");
  const [accountMenuOpen, setAccountMenuOpen] = useState(false);
  const [historyError, setHistoryError] = useState<string | null>(null);
  const accountMenuRef = useRef<HTMLDivElement | null>(null);

  const {
    user,
    signingOut,
    setSigningOut,
    clearSession,
    coreState,
    activeMode,
    activeSpecialists,
    verificationStatus,
    recentToolTraces,
    pendingApprovalsCount,
    setPendingApprovalsCount,
    sidebarCollapsed,
    toggleSidebar,
    contextPanelOpen,
    toggleContextPanel,
    resetConversation,
    setConversation,
  } = useVasStore();

  const isGuest = Boolean(user?.is_guest || user?.role === "guest");
  const visibleSystemRoutes = SYSTEM_ROUTES.filter((r) => !(isGuest && r.hideForGuest));
  const visibleAllRoutes = [
    { to: "/app", label: "Home", icon: Home },
    ...WORKSPACE_ROUTES,
    ...visibleSystemRoutes,
  ];

  // Close account popover on outside click
  useEffect(() => {
    if (!accountMenuOpen) return;
    const onPointerDown = (ev: MouseEvent) => {
      if (accountMenuRef.current && !accountMenuRef.current.contains(ev.target as Node)) {
        setAccountMenuOpen(false);
      }
    };
    window.addEventListener("mousedown", onPointerDown);
    return () => window.removeEventListener("mousedown", onPointerDown);
  }, [accountMenuOpen]);

  // Keyboard shortcuts: ⌘K / Ctrl+K for command palette, ⌘B / Ctrl+B for sidebar collapse
  useEffect(() => {
    const onKey = (ev: KeyboardEvent) => {
      if ((ev.metaKey || ev.ctrlKey) && ev.key.toLowerCase() === "k") {
        ev.preventDefault();
        setPaletteOpen((v) => !v);
        setPaletteQuery("");
      } else if ((ev.metaKey || ev.ctrlKey) && ev.key.toLowerCase() === "b") {
        ev.preventDefault();
        toggleSidebar();
      } else if (ev.key === "Escape") {
        setPaletteOpen(false);
        setMobileMenuOpen(false);
        setAccountMenuOpen(false);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [toggleSidebar]);

  const { data: approvals } = useQuery({
    queryKey: ["approvals", "pending", user?.id],
    queryFn: () => api.get<Array<Record<string, unknown>>>("/api/v1/approvals?status=pending"),
    enabled: Boolean(user),
    refetchInterval: 20000,
    refetchIntervalInBackground: false,
  });

  useEffect(() => {
    if (approvals) setPendingApprovalsCount(approvals.length);
  }, [approvals, setPendingApprovalsCount]);

  const { data: conversations = [] } = useQuery({
    queryKey: ["brain", "conversations", user?.id],
    queryFn: () =>
      api.get<Array<{ id: string; title: string; last_mode: string }>>("/api/v1/brain/conversations"),
    enabled: Boolean(user),
  });

  const { data: modelDiag } = useQuery({
    queryKey: ["models", "diagnostics", user?.id],
    queryFn: () => api.get<Record<string, unknown>>("/api/v1/models/diagnostics"),
    enabled: Boolean(user && !isGuest),
    staleTime: 30000,
    retry: false,
  });

  const modelStatusLabel = isGuest
    ? "Guest demo sandbox"
    : String(modelDiag?.status_label || "Model status");
  const activeModelId = isGuest ? "" : String(modelDiag?.active_model || "");

  const handleLoadConversation = async (convId: string) => {
    setHistoryError(null);
    try {
      const msgs = await api.get<
        Array<{ id: string; role: "user" | "assistant"; content: string; mode?: string; created_at: string; metadata?: Record<string, unknown> }>
      >(`/api/v1/brain/conversations/${encodeURIComponent(convId)}`);
      setConversation(
        convId,
        msgs.map((m) => ({
          id: m.id,
          role: m.role,
          content: m.content,
          mode: m.mode,
          timestamp: m.created_at,
          verification_status: typeof m.metadata?.verification_status === "string" ? m.metadata.verification_status : undefined,
          specialists: Array.isArray(m.metadata?.specialists) ? m.metadata.specialists as string[] : [],
          provider: typeof m.metadata?.provider === "string" ? m.metadata.provider : undefined,
          model: typeof m.metadata?.model === "string" ? m.metadata.model : undefined,
          is_fixture: m.metadata?.is_fixture === true,
          degraded: m.metadata?.degraded === true,
        }))
      );
      navigate("/app");
      setMobileMenuOpen(false);
    } catch (err) {
      setHistoryError(err instanceof Error ? err.message : "Unable to load this conversation. Please try again.");
    }
  };

  const handleSignOut = async () => {
    setSigningOut(true);
    setAccountMenuOpen(false);
    try {
      await api.logout();
    } finally {
      queryClient.clear();
      clearSession();
      navigate("/", { replace: true });
    }
  };

  const navLinkClass = ({ isActive }: { isActive: boolean }) =>
    `flex h-8 items-center justify-between rounded-md px-2 text-[13px] transition-colors duration-150 ${
      sidebarCollapsed ? "justify-center px-0" : ""
    } ${
      isActive
        ? "bg-[#202126] text-[#F0F1F3]"
        : "text-[#A0A4AD] hover:bg-[#17181B] hover:text-[#F0F1F3]"
    }`;

  const sidebarContent = (
    <div className="flex h-full flex-col gap-3 bg-[#111214] px-2 py-3">
      {/* Top Brand Header matching vas-frontend */}
      <div className={`flex h-8 shrink-0 items-center ${sidebarCollapsed ? "justify-center" : "justify-between pl-2"}`}>
        {!sidebarCollapsed && (
          <button
            type="button"
            onClick={() => {
              navigate("/app");
              setMobileMenuOpen(false);
            }}
            className="flex items-center gap-2.5 rounded-sm text-left"
          >
            <VasMark size={24} />
            <span className="font-mono text-[13px] font-medium tracking-[0.28em] text-[#F0F1F3]">VAS</span>
          </button>
        )}
        <button
          type="button"
          onClick={toggleSidebar}
          aria-label={sidebarCollapsed ? "Expand navigation" : "Collapse navigation"}
          title={`${sidebarCollapsed ? "Expand" : "Collapse"} sidebar (Ctrl+B)`}
          className="hidden h-8 w-8 items-center justify-center rounded-md text-[#7C818B] transition-colors hover:bg-[#17181B] hover:text-[#F0F1F3] lg:flex"
        >
          {sidebarCollapsed ? <PanelLeftOpen className="h-4 w-4" /> : <PanelLeftClose className="h-4 w-4" />}
        </button>
      </div>

      {/* Scrollable Navigation matching vas-frontend hierarchy */}
      <nav aria-label="VAS Workspaces" className="flex flex-1 flex-col gap-4 overflow-y-auto pr-0.5">
        {/* Primary Actions */}
        <div className="flex flex-col gap-px">
          <button
            type="button"
            onClick={() => {
              resetConversation();
              navigate("/app");
              setMobileMenuOpen(false);
            }}
            title={sidebarCollapsed ? "New conversation" : undefined}
            className={`mb-2 flex h-8 items-center gap-2.5 rounded-md border border-[#373A40] px-2 text-[13px] text-[#F0F1F3] transition-colors hover:bg-[#17181B] ${
              sidebarCollapsed ? "justify-center px-0" : ""
            }`}
          >
            <Plus className="h-4 w-4 shrink-0" aria-hidden="true" />
            {sidebarCollapsed ? <span className="sr-only">New conversation</span> : <span>New conversation</span>}
          </button>

          <NavLink
            to="/app"
            end
            onClick={() => setMobileMenuOpen(false)}
            title={sidebarCollapsed ? "Home" : undefined}
            className={navLinkClass}
          >
            <span className={`flex items-center gap-2.5 truncate ${sidebarCollapsed ? "justify-center" : ""}`}>
              <Home className="h-4 w-4 shrink-0" aria-hidden="true" />
              {sidebarCollapsed ? <span className="sr-only">Home</span> : <span className="truncate">Home</span>}
            </span>
          </NavLink>
        </div>

        {/* WORKSPACES group */}
        <div className={sidebarCollapsed ? "flex flex-col gap-px border-t border-[#27292E] pt-2" : "flex flex-col gap-px"}>
          {!sidebarCollapsed && (
            <button
              type="button"
              onClick={() => setWorkspacesOpen((v) => !v)}
              aria-expanded={workspacesOpen}
              className="flex h-7 items-center gap-1 px-2 text-[11px] font-medium tracking-wide text-[#7C818B] uppercase hover:text-[#A0A4AD]"
            >
              <ChevronRight
                className={`h-3 w-3 transition-transform duration-150 ${workspacesOpen ? "rotate-90" : ""}`}
                aria-hidden="true"
              />
              <span>Workspaces</span>
            </button>
          )}
          {(workspacesOpen || sidebarCollapsed) && (
            <div className="flex flex-col gap-px">
              {WORKSPACE_ROUTES.map((item) => {
                const Icon = item.icon;
                return (
                  <NavLink
                    key={item.to}
                    to={item.to}
                    onClick={() => setMobileMenuOpen(false)}
                    title={sidebarCollapsed ? item.label : undefined}
                    className={navLinkClass}
                  >
                    <span className={`flex items-center gap-2.5 truncate ${sidebarCollapsed ? "justify-center" : ""}`}>
                      <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                      {sidebarCollapsed ? <span className="sr-only">{item.label}</span> : <span className="truncate">{item.label}</span>}
                    </span>
                  </NavLink>
                );
              })}
            </div>
          )}
        </div>

        {/* SYSTEM group */}
        <div className={sidebarCollapsed ? "flex flex-col gap-px border-t border-[#27292E] pt-2" : "flex flex-col gap-px"}>
          {!sidebarCollapsed && (
            <button
              type="button"
              onClick={() => setSystemOpen((v) => !v)}
              aria-expanded={systemOpen}
              className="flex h-7 items-center gap-1 px-2 text-[11px] font-medium tracking-wide text-[#7C818B] uppercase hover:text-[#A0A4AD]"
            >
              <ChevronRight
                className={`h-3 w-3 transition-transform duration-150 ${systemOpen ? "rotate-90" : ""}`}
                aria-hidden="true"
              />
              <span>System</span>
            </button>
          )}
          {(systemOpen || sidebarCollapsed) && (
            <div className="flex flex-col gap-px">
              {visibleSystemRoutes.map((item) => {
                const Icon = item.icon;
                return (
                  <NavLink
                    key={item.to}
                    to={item.to}
                    onClick={() => setMobileMenuOpen(false)}
                    title={sidebarCollapsed ? item.label : undefined}
                    className={navLinkClass}
                  >
                    <span className={`flex items-center gap-2.5 truncate ${sidebarCollapsed ? "justify-center" : ""}`}>
                      <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                      {sidebarCollapsed ? <span className="sr-only">{item.label}</span> : <span className="truncate">{item.label}</span>}
                    </span>
                    {!sidebarCollapsed && item.to === "/app/trust" && pendingApprovalsCount > 0 && (
                      <span className="rounded bg-[#E1B36A]/20 px-1.5 py-0.5 font-mono text-[10px] font-medium text-[#E1B36A]">
                        {pendingApprovalsCount}
                      </span>
                    )}
                  </NavLink>
                );
              })}
            </div>
          )}
        </div>

        {/* CONVERSATIONS directly under System dropdown */}
        {!sidebarCollapsed && (
          <div className="flex flex-col gap-px border-t border-[#27292E] pt-3">
            <button
              type="button"
              onClick={() => setConversationsOpen((v) => !v)}
              aria-expanded={conversationsOpen}
              className="flex h-7 items-center gap-1 px-2 text-[11px] font-medium tracking-wide text-[#7C818B] uppercase hover:text-[#A0A4AD]"
            >
              <ChevronRight
                className={`h-3 w-3 transition-transform duration-150 ${conversationsOpen ? "rotate-90" : ""}`}
                aria-hidden="true"
              />
              <span>Conversations</span>
            </button>
            {conversationsOpen && (
              <div className="flex flex-col gap-px">
                {conversations.length === 0 ? (
                  <p className="px-2 py-1.5 text-xs text-[#696E78]">No conversations yet</p>
                ) : (
                  conversations.slice(0, 8).map((c) => (
                    <button
                      key={c.id}
                      type="button"
                      onClick={() => void handleLoadConversation(c.id)}
                      className="flex h-8 w-full items-center gap-2 rounded-md px-2 text-left text-[13px] text-[#A0A4AD] transition-colors hover:bg-[#17181B] hover:text-[#F0F1F3]"
                    >
                      <MessageSquare className="h-3.5 w-3.5 shrink-0 text-[#7C818B]" aria-hidden="true" />
                      <span className="truncate">{c.title}</span>
                    </button>
                  ))
                )}
              </div>
            )}
          </div>
        )}
      </nav>

      {/* Compact User Account Footer & Popover */}
      {user && (
        <div ref={accountMenuRef} className="relative shrink-0 border-t border-[#27292E] pt-2.5">
          {accountMenuOpen && (
            <div
              role="menu"
              aria-label="User account menu"
              className="absolute bottom-full left-0 z-50 mb-2 w-56 rounded-lg border border-[#373A40] bg-[#141519] p-1.5 shadow-2xl"
            >
              <div className="border-b border-[#27292E] px-2.5 py-2">
                <div className="flex items-center justify-between gap-2">
                  <span className="truncate text-xs font-medium text-[#F0F1F3]">{user.display_name}</span>
                  {isGuest && (
                    <span className="shrink-0 rounded bg-[#9B8AFB]/15 px-1.5 py-0.5 font-mono text-[10px] text-[#A89AFC]">
                      Guest
                    </span>
                  )}
                </div>
                <div className="mt-0.5 truncate text-[11px] text-[#7C818B]">
                  {isGuest ? "Isolated temporary demo" : user.email}
                </div>
              </div>

              <div className="mt-1 space-y-0.5">
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    setAccountMenuOpen(false);
                    setMobileMenuOpen(false);
                    navigate("/app/settings");
                  }}
                  className="flex w-full items-center gap-2 rounded-md px-2.5 py-1.5 text-left text-xs text-[#A0A4AD] transition-colors hover:bg-[#202126] hover:text-[#F0F1F3]"
                >
                  <Settings className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Account settings</span>
                </button>

                {isGuest && (
                  <button
                    type="button"
                    role="menuitem"
                    onClick={() => {
                      setAccountMenuOpen(false);
                      setMobileMenuOpen(false);
                      navigate("/register");
                    }}
                    className="flex w-full items-center gap-2 rounded-md px-2.5 py-1.5 text-left text-xs text-[#A89AFC] transition-colors hover:bg-[#202126]"
                  >
                    <UserPlus className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Create full account</span>
                  </button>
                )}

                <button
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    setAccountMenuOpen(false);
                    setMobileMenuOpen(false);
                    navigate("/");
                  }}
                  className="flex w-full items-center gap-2 rounded-md px-2.5 py-1.5 text-left text-xs text-[#A0A4AD] transition-colors hover:bg-[#202126] hover:text-[#F0F1F3]"
                >
                  <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Overview page</span>
                </button>
              </div>

              <div className="mt-1 border-t border-[#27292E] pt-1">
                <button
                  type="button"
                  role="menuitem"
                  disabled={signingOut}
                  onClick={() => void handleSignOut()}
                  className="flex w-full items-center gap-2 rounded-md px-2.5 py-1.5 text-left text-xs text-[#E27D83] transition-colors hover:bg-[#E27D83]/10 disabled:opacity-50"
                >
                  <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>{signingOut ? "Signing out..." : "Sign out"}</span>
                </button>
              </div>
            </div>
          )}

          <button
            type="button"
            onClick={() => setAccountMenuOpen((v) => !v)}
            aria-expanded={accountMenuOpen}
            aria-haspopup="menu"
            aria-label="Account menu"
            title={sidebarCollapsed ? `${user.display_name} (${user.email})` : undefined}
            className={`flex w-full items-center gap-2.5 rounded-md px-2 py-1.5 text-left transition-colors hover:bg-[#17181B] ${
              sidebarCollapsed ? "justify-center px-0" : "justify-between"
            }`}
          >
            <div className="flex min-w-0 items-center gap-2.5">
              <span
                className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-md border text-[11px] font-medium ${
                  isGuest
                    ? "border-[#9B8AFB]/35 bg-[#9B8AFB]/10 text-[#A89AFC]"
                    : "border-[#2F3238] bg-[#17181B] text-[#F0F1F3]"
                }`}
              >
                {getInitials(user.display_name, user.email)}
              </span>
              {!sidebarCollapsed && (
                <div className="min-w-0">
                  <div className="truncate text-xs font-medium text-[#F0F1F3]">{user.display_name}</div>
                  <div className="truncate text-[11px] text-[#7C818B]">
                    {isGuest ? "Guest sandbox" : user.email}
                  </div>
                </div>
              )}
            </div>
            {!sidebarCollapsed && <ChevronsUpDown className="h-3.5 w-3.5 shrink-0 text-[#696E78]" aria-hidden="true" />}
          </button>
        </div>
      )}
    </div>
  );

  const filteredPalette = visibleAllRoutes.filter((r) =>
    r.label.toLowerCase().includes(paletteQuery.trim().toLowerCase())
  );

  return (
    <div className="flex h-screen w-full overflow-hidden bg-[#0B0C0E] text-[#F0F1F3]">
      {/* Desktop Left Sidebar matching vas-frontend (w-60 / w-14) */}
      <aside
        className={`hidden shrink-0 border-r border-[#27292E] bg-[#111214] transition-[width] duration-200 lg:block ${
          sidebarCollapsed ? "w-14" : "w-60"
        }`}
      >
        {sidebarContent}
      </aside>

      {/* Mobile Sidebar Drawer */}
      {mobileMenuOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden" role="dialog" aria-modal="true" aria-label="Navigation menu">
          <div className="w-64 shrink-0 border-r border-[#27292E] bg-[#111214]">{sidebarContent}</div>
          <button
            type="button"
            aria-label="Close navigation"
            className="flex flex-1 items-start justify-start bg-black/60 p-3.5"
            onClick={() => setMobileMenuOpen(false)}
          >
            <span className="inline-flex rounded-md border border-[#27292E] bg-[#111214] p-1.5 text-[#F0F1F3]">
              <X className="h-4 w-4" />
            </span>
          </button>
        </div>
      )}

      {/* Main Column — Zero "Command Center" top bar on desktop */}
      <div className="relative flex min-w-0 flex-1 flex-col">
        {/* Mobile-only slim top navigation bar */}
        <header className="flex h-12 shrink-0 items-center justify-between border-b border-[#27292E] bg-[#0B0C0E] px-3 lg:hidden">
          <button
            type="button"
            aria-label="Open menu"
            onClick={() => setMobileMenuOpen(true)}
            className="flex h-9 w-9 items-center justify-center rounded-md text-[#A0A4AD] hover:bg-[#17181B] hover:text-[#F0F1F3]"
          >
            <Menu className="h-5 w-5" />
          </button>
          <button
            type="button"
            onClick={() => navigate("/app")}
            className="flex items-center gap-2"
          >
            <VasMark size={18} />
            <span className="font-mono text-xs font-medium tracking-[0.28em] text-[#F0F1F3]">VAS</span>
          </button>
          <button
            type="button"
            onClick={toggleContextPanel}
            aria-label={contextPanelOpen ? "Hide contextual panel" : "Show contextual panel"}
            className="flex h-9 w-9 items-center justify-center rounded-md text-[#A0A4AD] hover:bg-[#17181B] hover:text-[#F0F1F3]"
          >
            {contextPanelOpen ? <PanelRightClose className="h-4 w-4" /> : <PanelRightOpen className="h-4 w-4" />}
          </button>
        </header>

        {/* Discreet floating top-right status & context controls on desktop */}
        <div className="pointer-events-none fixed top-3 right-4 z-20 hidden items-center gap-2 lg:flex">
          <div className="pointer-events-auto flex items-center gap-2">
            <button
              type="button"
              onClick={() => navigate("/app/settings")}
              title={
                isGuest
                  ? "Isolated guest demo session — click for session details"
                  : activeModelId
                    ? `Active model: ${activeModelId}`
                    : "Configure model providers"
              }
              className="inline-flex items-center gap-2 rounded-md border border-[#27292E] bg-[#111214]/90 px-2.5 py-1 text-[11px] text-[#A0A4AD] backdrop-blur-sm transition-colors hover:border-[#373A40] hover:text-[#F0F1F3]"
            >
              <span
                className={`h-1.5 w-1.5 rounded-full ${
                  isGuest
                    ? "bg-[#9B8AFB]"
                    : modelStatusLabel === "Oracle connected"
                      ? "bg-[#70C69B]"
                      : modelStatusLabel.includes("unavailable")
                        ? "bg-[#E27D83]"
                        : "bg-[#81B4E8]"
                }`}
              />
              <span>{modelStatusLabel}</span>
              {activeModelId && <span className="font-mono text-[10px] text-[#7C818B]">{activeModelId}</span>}
            </button>

            {pendingApprovalsCount > 0 && (
              <button
                type="button"
                onClick={() => navigate("/app/trust")}
                className="rounded-md border border-[#E1B36A]/35 bg-[#E1B36A]/10 px-2 py-1 text-[11px] font-medium text-[#E1B36A] hover:bg-[#E1B36A]/20"
              >
                {pendingApprovalsCount} pending
              </button>
            )}

            <button
              type="button"
              onClick={toggleContextPanel}
              aria-label={contextPanelOpen ? "Hide contextual panel" : "Show contextual panel"}
              title="Toggle execution context"
              className={`rounded-md p-1.5 transition-colors ${
                contextPanelOpen
                  ? "bg-[#202126] text-[#F0F1F3]"
                  : "text-[#7C818B] hover:bg-[#17181B] hover:text-[#F0F1F3]"
              }`}
            >
              {contextPanelOpen ? <PanelRightClose className="h-4 w-4" /> : <PanelRightOpen className="h-4 w-4" />}
            </button>
          </div>
        </div>

        <main className="flex-1 overflow-x-hidden overflow-y-auto px-4 py-5 sm:px-8 sm:py-6">
          {historyError && <p role="alert" className="mb-3 rounded border border-[#E27D83]/40 p-3 text-xs text-[#E27D83]">{historyError}</p>}
          <ErrorBoundary>
            <Outlet />
          </ErrorBoundary>
        </main>
      </div>

      {/* Collapsible Contextual Intelligence Drawer — Closed by default when idle */}
      {contextPanelOpen && (
        <aside
          aria-label="Contextual Intelligence Panel"
          className="fixed inset-y-0 right-0 z-40 flex w-72 shrink-0 flex-col border-l border-[#27292E] bg-[#111214] p-4 shadow-2xl xl:static xl:shadow-none"
        >
          <div className="flex items-center justify-between border-b border-[#27292E] pb-3">
            <span className="text-xs font-medium text-[#F0F1F3]">Execution Context</span>
            <button
              type="button"
              aria-label="Close context panel"
              onClick={toggleContextPanel}
              className="rounded p-1 text-[#7C818B] hover:text-[#F0F1F3]"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>

          <div className="mt-4 flex-1 space-y-5 overflow-y-auto text-xs">
            <div className="space-y-1.5">
              <div className="text-[11px] text-[#7C818B]">Status</div>
              <div className="flex items-center justify-between">
                <StatusPill value={coreState} />
                {verificationStatus && <StatusPill value={verificationStatus} />}
              </div>
              {activeMode && (
                <div className="font-mono text-[11px] text-[#A0A4AD]">Mode: {activeMode.replace("_", " ")}</div>
              )}
            </div>

            <div className="border-t border-[#27292E] pt-4">
              <div className="mb-2 text-[11px] text-[#7C818B]">Active specialists</div>
              {activeSpecialists.length === 0 ? (
                <p className="text-[#7C818B]">No specialists active yet.</p>
              ) : (
                <div className="flex flex-wrap gap-1.5">
                  {activeSpecialists.map((sp) => (
                    <span key={sp} className="rounded bg-[#17181B] px-2 py-0.5 font-mono text-[11px] text-[#F0F1F3]">
                      {sp.replace(/_/g, " ")}
                    </span>
                  ))}
                </div>
              )}
            </div>

            <div className="border-t border-[#27292E] pt-4">
              <div className="mb-2 text-[11px] text-[#7C818B]">Tool observations</div>
              {recentToolTraces.length === 0 ? (
                <p className="text-[#7C818B]">Tool executions will appear here when invoked.</p>
              ) : (
                <div className="space-y-1.5 font-mono text-[11px]">
                  {recentToolTraces.slice(0, 8).map((tr, i) => (
                    <div key={i} className="flex items-center justify-between gap-2 py-0.5">
                      <span className="truncate text-[#F0F1F3]">{tr.tool_name}</span>
                      <StatusPill value={tr.outcome} />
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </aside>
      )}

      {/* Raycast-style ⌘K Command Palette */}
      {paletteOpen && (
        <div
          className="fixed inset-0 z-50 flex items-start justify-center bg-black/60 pt-24 px-4"
          role="dialog"
          aria-modal="true"
          aria-label="Command palette"
          onClick={() => setPaletteOpen(false)}
        >
          <div
            className="w-full max-w-lg overflow-hidden rounded-xl border border-[#373A40] bg-[#111214] shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center gap-2.5 border-b border-[#27292E] px-3.5 py-2.5">
              <Search className="h-4 w-4 text-[#7C818B]" />
              <input
                autoFocus
                value={paletteQuery}
                onChange={(e) => setPaletteQuery(e.target.value)}
                placeholder="Jump to workspace or action..."
                className="flex-1 bg-transparent text-sm text-[#F0F1F3] placeholder-[#7C818B] focus:outline-none"
              />
              <kbd className="rounded border border-[#27292E] px-1.5 py-0.5 font-mono text-[10px] text-[#7C818B]">ESC</kbd>
            </div>
            <div className="max-h-72 overflow-y-auto p-1.5">
              <button
                type="button"
                onClick={() => {
                  resetConversation();
                  navigate("/app");
                  setPaletteOpen(false);
                }}
                className="flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 text-left text-xs text-[#F0F1F3] hover:bg-[#17181B]"
              >
                <Plus className="h-3.5 w-3.5 text-[#A89AFC]" />
                <span>Start new conversation</span>
              </button>
              {filteredPalette.map((r) => {
                const Icon = r.icon;
                return (
                  <button
                    key={r.to}
                    type="button"
                    onClick={() => {
                      navigate(r.to);
                      setPaletteOpen(false);
                    }}
                    className="flex w-full items-center justify-between rounded-md px-2.5 py-2 text-left text-xs text-[#A0A4AD] hover:bg-[#17181B] hover:text-[#F0F1F3]"
                  >
                    <span className="flex items-center gap-2.5">
                      <Icon className="h-3.5 w-3.5" />
                      <span>{r.label}</span>
                    </span>
                    <Command className="h-3 w-3 text-[#7C818B]" />
                  </button>
                );
              })}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
