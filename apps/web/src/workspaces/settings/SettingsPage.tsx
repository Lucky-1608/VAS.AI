import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertCircle, Check, RefreshCw, Server, SlidersHorizontal, User as UserIcon, Zap } from "lucide-react";
import { api } from "../../lib/api";
import { AccentTheme, useVasStore } from "../../stores/useVasStore";
import { StatusPill, SurfacePanel } from "../../components/ui/Primitives";

interface ProviderRow {
  name: string;
  display_name?: string;
  model: string;
  enabled: boolean;
  healthy: boolean;
  is_local: boolean;
  is_fixture: boolean;
  circuit_state: string;
  blocker_reason?: string;
  requests_last_minute: number;
  rpm_cap: number;
  endpoint_display?: string;
  discovered_models?: string[];
  last_latency_ms?: number | null;
  last_connected_at?: string | null;
  last_error?: string;
  max_concurrency?: number;
}

interface DiagnosticsPayload {
  primary_provider?: string;
  fallback_enabled?: boolean;
  active_provider?: string;
  active_model?: string;
  status_label?: string;
  privacy_mode?: string;
  provider_order?: string[];
  rpm_cap?: number;
  providers?: ProviderRow[];
  recent_usage?: Array<Record<string, unknown>>;
}

export const SettingsPage: React.FC = () => {
  const queryClient = useQueryClient();
  const { user, setUser, accent, setAccent, reducedMotion, setReducedMotion, webglEnabled, setWebglEnabled } = useVasStore();

  const [displayName, setDisplayName] = useState(user?.display_name || "");
  const [timezone, setTimezone] = useState(user?.timezone || "UTC");
  const [profileBusy, setProfileBusy] = useState(false);
  const [profileNotice, setProfileNotice] = useState<{ tone: "ok" | "error"; text: string } | null>(null);

  const [selectedOracleModel, setSelectedOracleModel] = useState("");
  const [fallbackEnabled, setFallbackEnabled] = useState(true);
  const [oracleConcurrency, setOracleConcurrency] = useState(1);
  const [actionBusy, setActionBusy] = useState<"test" | "discover" | "save" | null>(null);
  const [actionNotice, setActionNotice] = useState<{ tone: "ok" | "warn" | "error"; text: string } | null>(null);

  const isGuest = Boolean(user?.is_guest || user?.role === "guest");
  const canManageModels = !isGuest && (user?.role === "admin" || user?.role === "manager");

  useEffect(() => {
    if (user) {
      setDisplayName(user.display_name);
      setTimezone(user.timezone || "UTC");
    }
  }, [user]);

  const saveProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    if (isGuest) return;
    setProfileBusy(true);
    setProfileNotice(null);
    try {
      const updated = await api.updateProfile({
        display_name: displayName.trim(),
        timezone: timezone.trim() || "UTC",
      });
      setUser(updated);
      setProfileNotice({ tone: "ok", text: "Account profile saved." });
    } catch (err) {
      setProfileNotice({
        tone: "error",
        text: err instanceof Error ? err.message : "Failed to update profile",
      });
    } finally {
      setProfileBusy(false);
    }
  };

  const {
    data: diag,
    isLoading,
    isError,
    error,
    refetch,
  } = useQuery({
    queryKey: ["models", "diagnostics", user?.id],
    queryFn: () => api.get<DiagnosticsPayload>("/api/v1/models/diagnostics"),
    enabled: Boolean(user && !isGuest),
    retry: 0,
  });

  const providers = diag?.providers || [];
  const oracleProvider = providers.find((p) => p.name === "oracle_ollama");
  const otherProviders = providers.filter((p) => p.name !== "oracle_ollama");

  useEffect(() => {
    if (!diag) return;
    if (typeof diag.fallback_enabled === "boolean") {
      setFallbackEnabled(diag.fallback_enabled);
    }
    if (oracleProvider) {
      if (oracleProvider.model && !selectedOracleModel) {
        setSelectedOracleModel(oracleProvider.model);
      }
      if (typeof oracleProvider.max_concurrency === "number") {
        setOracleConcurrency(oracleProvider.max_concurrency);
      }
    }
  }, [diag, oracleProvider, selectedOracleModel]);

  const runOracleAction = async (kind: "test" | "discover") => {
    setActionBusy(kind);
    setActionNotice(null);
    try {
      const endpoint = kind === "test" ? "/api/v1/models/oracle/test" : "/api/v1/models/oracle/discover";
      const res = await api.post<Record<string, unknown>>(endpoint);
      const connected = Boolean(res.connected);
      const discovered = (res.models as string[]) || [];
      if (connected) {
        const chosen = String(res.selected_model || discovered[0] || "");
        if (chosen) setSelectedOracleModel(chosen);
        setActionNotice({
          tone: "ok",
          text: `Connected to Oracle endpoint (${String(res.latency_ms ?? "—")} ms). Discovered ${discovered.length} model(s).`,
        });
      } else {
        setActionNotice({
          tone: "warn",
          text: String(res.error || `Oracle status: ${String(res.status || "unavailable")}`),
        });
      }
      await queryClient.invalidateQueries({ queryKey: ["models", "diagnostics"] });
    } catch (e) {
      setActionNotice({
        tone: "error",
        text: e instanceof Error ? e.message : "Oracle check failed",
      });
    } finally {
      setActionBusy(null);
    }
  };

  const saveModelConfig = async () => {
    setActionBusy("save");
    setActionNotice(null);
    try {
      await api.put("/api/v1/models/config", {
        primary_provider: "oracle_ollama",
        oracle_model: selectedOracleModel || null,
        fallback_enabled: fallbackEnabled,
        oracle_max_concurrency: oracleConcurrency,
      });
      setActionNotice({ tone: "ok", text: "Model gateway configuration updated." });
      await queryClient.invalidateQueries({ queryKey: ["models", "diagnostics"] });
    } catch (e) {
      setActionNotice({
        tone: "error",
        text: e instanceof Error ? e.message : "Failed to save configuration",
      });
    } finally {
      setActionBusy(null);
    }
  };

  const discoveredModels = oracleProvider?.discovered_models || [];

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      {/* Page header */}
      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-[#27292E] pb-4">
        <div>
          <h1 className="text-lg font-medium tracking-tight text-[#F0F1F3]">Account, Models & Settings</h1>
          <p className="mt-1 text-xs text-[#696E78]">
            Manage your account profile, inference providers, and workspace preferences. Credentials are kept strictly server-side.
          </p>
        </div>
        {diag?.status_label && (
          <StatusPill value={diag.active_provider === "oracle_ollama" ? "connected" : "fallback"} />
        )}
      </div>

      {/* Account Profile / Guest Sandbox Notice */}
      {isGuest ? (
        <SurfacePanel
          title="Temporary Guest Demonstration Session"
          subtitle="Isolated evaluation sandbox with bounded request allowance"
          action={<StatusPill value="guest" />}
        >
          <div className="flex flex-wrap items-center justify-between gap-4 text-xs">
            <div className="space-y-1 text-[#A0A4AD]">
              <p>
                You are exploring VAS in an isolated temporary guest tenant. Private personal memory and provider configuration are restricted in guest mode.
              </p>
              <p className="font-mono text-[11px] text-[#7C818B]">
                Requests remaining: {user?.guest_requests_remaining ?? "—"} / {user?.guest_request_limit ?? 60}
                {user?.expires_at ? ` · Expires ${user.expires_at.slice(0, 19).replace("T", " ")} UTC` : ""}
              </p>
            </div>
            <Link
              to="/register"
              className="rounded-md bg-[#F0F1F3] px-3.5 py-2 text-xs font-medium text-[#0B0C0E] transition-opacity hover:opacity-90"
            >
              Create full account
            </Link>
          </div>
        </SurfacePanel>
      ) : (
        <SurfacePanel
          title="Account Profile"
          subtitle="Personal identity for your isolated VAS workspace"
          action={
            <span className="inline-flex items-center gap-1.5 font-mono text-[11px] text-[#7C818B]">
              <UserIcon className="h-3.5 w-3.5" />
              {user?.role}
            </span>
          }
        >
          <form onSubmit={saveProfile} className="space-y-4 text-xs">
            <div className="grid gap-4 sm:grid-cols-3">
              <div>
                <label htmlFor="profile-name" className="mb-1.5 block text-[#A0A4AD]">
                  Display name
                </label>
                <input
                  id="profile-name"
                  value={displayName}
                  onChange={(e) => setDisplayName(e.target.value)}
                  className="w-full rounded-md border border-[#27292E] bg-[#0B0C0E] px-3 py-2 text-xs text-[#F0F1F3]"
                />
              </div>
              <div>
                <label htmlFor="profile-email" className="mb-1.5 block text-[#A0A4AD]">
                  Email
                </label>
                <input
                  id="profile-email"
                  value={user?.email || ""}
                  disabled
                  className="w-full rounded-md border border-[#27292E] bg-[#0B0C0E]/60 px-3 py-2 text-xs text-[#7C818B]"
                />
              </div>
              <div>
                <label htmlFor="profile-tz" className="mb-1.5 block text-[#A0A4AD]">
                  Timezone
                </label>
                <input
                  id="profile-tz"
                  value={timezone}
                  onChange={(e) => setTimezone(e.target.value)}
                  placeholder="UTC"
                  className="w-full rounded-md border border-[#27292E] bg-[#0B0C0E] px-3 py-2 font-mono text-xs text-[#F0F1F3]"
                />
              </div>
            </div>

            {profileNotice && (
              <div
                className={`rounded-md border px-3 py-2 text-xs ${
                  profileNotice.tone === "ok"
                    ? "border-[#70C69B]/30 bg-[#70C69B]/5 text-[#70C69B]"
                    : "border-[#E27D83]/30 bg-[#E27D83]/5 text-[#E27D83]"
                }`}
              >
                {profileNotice.text}
              </div>
            )}

            <div className="flex justify-end border-t border-[#27292E] pt-3">
              <button
                type="submit"
                disabled={profileBusy}
                className="inline-flex items-center gap-1.5 rounded-md bg-[#F0F1F3] px-3.5 py-1.5 text-xs font-medium text-[#0B0C0E] transition-opacity hover:opacity-90 disabled:opacity-40"
              >
                <Check className="h-3.5 w-3.5" />
                {profileBusy ? "Saving..." : "Save profile"}
              </button>
            </div>
          </form>
        </SurfacePanel>
      )}

      {/* Diagnostics error banner */}
      {!isGuest && isError && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[#E27D83]/30 bg-[#111214] px-4 py-3 text-xs">
          <div className="flex items-center gap-2 text-[#E27D83]">
            <AlertCircle className="h-4 w-4 shrink-0" />
            <span>
              Unable to load live model diagnostics ({error instanceof Error ? error.message : "Server error"}).
            </span>
          </div>
          <button
            type="button"
            onClick={() => void refetch()}
            className="rounded-md border border-[#373A40] bg-[#17181B] px-2.5 py-1 text-xs text-[#F0F1F3] hover:bg-[#202126]"
          >
            Retry
          </button>
        </div>
      )}

      {/* Preferred Inference Provider: Oracle — Self-hosted Ollama */}
      {!isGuest && (
      <SurfacePanel
        title="Oracle — Self-hosted Ollama"
        subtitle="Preferred primary inference backend via OpenAI-compatible HTTPS API"
        action={
          <div className="flex items-center gap-2">
            <StatusPill
              value={
                isLoading
                  ? "loading"
                  : oracleProvider?.healthy
                    ? "connected"
                    : oracleProvider?.enabled
                      ? "unreachable"
                      : "unconfigured"
              }
            />
          </div>
        }
      >
        {isLoading ? (
          <div className="h-24 animate-pulse rounded-md bg-[#17181B]" />
        ) : (
          <div className="space-y-4">
            {/* Key-value telemetry strip */}
            <div className="grid gap-3 rounded-md border border-[#27292E] bg-[#0B0C0E] p-3.5 text-xs sm:grid-cols-2 lg:grid-cols-[1.8fr_1fr_0.9fr_1fr]">
              <div className="min-w-0">
                <div className="text-[11px] text-[#696E78]">Endpoint</div>
                <div className="mt-1 break-all font-mono text-[12px] text-[#F0F1F3]" title={oracleProvider?.endpoint_display || "Not configured"}>
                  {oracleProvider?.endpoint_display || "https://jarvis-ollama-in.duckdns.org/v1"}
                </div>
              </div>
              <div className="min-w-0">
                <div className="text-[11px] text-[#696E78]">Active model</div>
                <div className="mt-1 truncate font-mono text-[12px] text-[#F0F1F3]">
                  {oracleProvider?.model || "Pending discovery"}
                </div>
              </div>
              <div className="min-w-0">
                <div className="text-[11px] text-[#696E78]">Measured latency</div>
                <div className="mt-1 font-mono text-[12px] text-[#F0F1F3]">
                  {oracleProvider?.last_latency_ms != null ? `${oracleProvider.last_latency_ms} ms` : "Not measured"}
                </div>
              </div>
              <div className="min-w-0">
                <div className="text-[11px] text-[#696E78]">Last checked</div>
                <div className="mt-1 font-mono text-[12px] text-[#A0A4AD]">
                  {oracleProvider?.last_connected_at
                    ? oracleProvider.last_connected_at.slice(0, 19).replace("T", " ")
                    : "Never"}
                </div>
              </div>
            </div>

            {/* Honest unconfigured / blocker guidance */}
            {(oracleProvider?.blocker_reason || oracleProvider?.last_error) && (
              <div className="rounded-md border border-[#E1B36A]/25 bg-[#E1B36A]/5 px-3.5 py-2.5 text-xs text-[#E1B36A]">
                {oracleProvider.blocker_reason || oracleProvider.last_error}
              </div>
            )}

            {/* Controls */}
            <div className="grid gap-4 sm:grid-cols-3 text-xs">
              <div>
                <label htmlFor="oracle-model-select" className="mb-1.5 block text-[#A0A4AD]">
                  Model selection
                </label>
                {discoveredModels.length > 0 ? (
                  <select
                    id="oracle-model-select"
                    value={selectedOracleModel}
                    onChange={(e) => setSelectedOracleModel(e.target.value)}
                    disabled={!canManageModels}
                    className="w-full rounded-md border border-[#27292E] bg-[#0B0C0E] px-2.5 py-2 font-mono text-xs text-[#F0F1F3]"
                  >
                    {discoveredModels.map((m) => (
                      <option key={m} value={m}>
                        {m}
                      </option>
                    ))}
                  </select>
                ) : (
                  <input
                    id="oracle-model-select"
                    value={selectedOracleModel}
                    onChange={(e) => setSelectedOracleModel(e.target.value)}
                    disabled={!canManageModels}
                    placeholder="Auto-discover from /v1/models"
                    className="w-full rounded-md border border-[#27292E] bg-[#0B0C0E] px-2.5 py-2 font-mono text-xs text-[#F0F1F3] placeholder:text-[#696E78]"
                  />
                )}
              </div>

              <div>
                <label htmlFor="oracle-concurrency" className="mb-1.5 block text-[#A0A4AD]">
                  Max concurrent requests (CPU-safe)
                </label>
                <select
                  id="oracle-concurrency"
                  value={oracleConcurrency}
                  onChange={(e) => setOracleConcurrency(Number(e.target.value))}
                  disabled={!canManageModels}
                  className="w-full rounded-md border border-[#27292E] bg-[#0B0C0E] px-2.5 py-2 font-mono text-xs text-[#F0F1F3]"
                >
                  {[1, 2, 3, 4].map((n) => (
                    <option key={n} value={n}>
                      {n} concurrent {n === 1 ? "(recommended)" : ""}
                    </option>
                  ))}
                </select>
              </div>

              <div className="flex items-end">
                <label className="flex w-full items-center gap-2.5 rounded-md border border-[#27292E] bg-[#0B0C0E] px-3 py-2 text-[#F0F1F3]">
                  <input
                    type="checkbox"
                    checked={fallbackEnabled}
                    disabled={!canManageModels}
                    onChange={(e) => setFallbackEnabled(e.target.checked)}
                  />
                  <span>Enable automatic fallback</span>
                </label>
              </div>
            </div>

            {actionNotice && (
              <div
                className={`rounded-md border px-3 py-2 text-xs ${
                  actionNotice.tone === "ok"
                    ? "border-[#70C69B]/30 bg-[#70C69B]/5 text-[#70C69B]"
                    : actionNotice.tone === "warn"
                      ? "border-[#E1B36A]/30 bg-[#E1B36A]/5 text-[#E1B36A]"
                      : "border-[#E27D83]/30 bg-[#E27D83]/5 text-[#E27D83]"
                }`}
              >
                {actionNotice.text}
              </div>
            )}

            <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[#27292E] pt-3.5">
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  disabled={!canManageModels || actionBusy !== null}
                  onClick={() => void runOracleAction("test")}
                  className="inline-flex items-center gap-1.5 rounded-md border border-[#373A40] bg-[#17181B] px-3 py-1.5 text-xs font-medium text-[#F0F1F3] transition-colors hover:bg-[#202126] disabled:opacity-40"
                >
                  <Zap className="h-3.5 w-3.5 text-[#9B8AFB]" />
                  {actionBusy === "test" ? "Testing..." : "Test connection"}
                </button>
                <button
                  type="button"
                  disabled={!canManageModels || actionBusy !== null}
                  onClick={() => void runOracleAction("discover")}
                  className="inline-flex items-center gap-1.5 rounded-md border border-[#27292E] bg-[#0B0C0E] px-3 py-1.5 text-xs text-[#A0A4AD] transition-colors hover:border-[#373A40] hover:text-[#F0F1F3] disabled:opacity-40"
                >
                  <RefreshCw className={`h-3.5 w-3.5 ${actionBusy === "discover" ? "animate-spin" : ""}`} />
                  Refresh models
                </button>
              </div>

              <button
                type="button"
                disabled={!canManageModels || actionBusy !== null}
                onClick={() => void saveModelConfig()}
                className="inline-flex items-center gap-1.5 rounded-md bg-[#F0F1F3] px-3.5 py-1.5 text-xs font-medium text-[#0B0C0E] transition-opacity hover:opacity-90 disabled:opacity-40"
              >
                <Check className="h-3.5 w-3.5" />
                {actionBusy === "save" ? "Saving..." : "Save changes"}
              </button>
            </div>
          </div>
        )}
      </SurfacePanel>
      )}

      {/* Secondary / Fallback Providers Table */}
      {!isGuest && (
      <SurfacePanel
        title="Fallback & Secondary Providers"
        subtitle={
          diag
            ? `Routing order: ${(diag.provider_order || []).join(" → ")} · Rate cap: ${String(diag.rpm_cap ?? 20)} RPM`
            : "Checking configured providers..."
        }
        noPadding
      >
        <div className="divide-y divide-[#27292E] text-xs">
          {otherProviders.length === 0 && !isLoading ? (
            <div className="px-5 py-4 text-[#696E78]">No secondary providers registered.</div>
          ) : (
            otherProviders.map((p) => (
              <div key={p.name} className="flex flex-wrap items-center justify-between gap-3 px-5 py-3">
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <Server className="h-3.5 w-3.5 text-[#696E78]" />
                    <span className="font-medium text-[#F0F1F3]">{p.display_name || p.name}</span>
                    <span className="font-mono text-[11px] text-[#696E78]">{p.model}</span>
                  </div>
                  {p.blocker_reason && (
                    <p className="mt-1 text-[11px] text-[#696E78]">{p.blocker_reason}</p>
                  )}
                </div>
                <div className="flex items-center gap-3">
                  <span className="font-mono text-[11px] text-[#696E78]">
                    {p.requests_last_minute}/{p.rpm_cap} rpm · {p.circuit_state}
                  </span>
                  {p.is_fixture && <StatusPill value="fixture" />}
                  <StatusPill value={p.healthy ? "ok" : p.enabled ? "offline" : "disabled"} />
                </div>
              </div>
            ))
          )}
        </div>
      </SurfacePanel>
      )}

      {/* Workspace Appearance & Accessibility */}
      <SurfacePanel
        title="Interface & Accessibility"
        subtitle="Visual accent, motion sensitivity, and interactive core rendering"
      >
        <div className="grid gap-4 sm:grid-cols-3 text-xs">
          <div>
            <div className="mb-2 flex items-center gap-1.5 font-medium text-[#A0A4AD]">
              <SlidersHorizontal className="h-3.5 w-3.5" />
              Accent tone
            </div>
            <div className="flex gap-1.5">
              {(["violet", "cyan", "blue"] as AccentTheme[]).map((a) => (
                <button
                  key={a}
                  type="button"
                  onClick={() => setAccent(a)}
                  className={`rounded-md border px-3 py-1.5 capitalize transition-colors ${
                    accent === a
                      ? "border-[#9B8AFB]/60 bg-[#202126] text-[#F0F1F3]"
                      : "border-[#27292E] bg-[#0B0C0E] text-[#696E78] hover:text-[#A0A4AD]"
                  }`}
                >
                  {a}
                </button>
              ))}
            </div>
          </div>

          <label className="flex cursor-pointer items-center gap-2.5 rounded-md border border-[#27292E] bg-[#0B0C0E] p-3 text-[#F0F1F3]">
            <input type="checkbox" checked={reducedMotion} onChange={(e) => setReducedMotion(e.target.checked)} />
            <span>Reduced motion (static core)</span>
          </label>

          <label className="flex cursor-pointer items-center gap-2.5 rounded-md border border-[#27292E] bg-[#0B0C0E] p-3 text-[#F0F1F3]">
            <input type="checkbox" checked={webglEnabled} onChange={(e) => setWebglEnabled(e.target.checked)} />
            <span>Interactive 3D intelligence core</span>
          </label>
        </div>
      </SurfacePanel>

      {/* Recent Model Invocations */}
      {diag?.recent_usage && diag.recent_usage.length > 0 && (
        <SurfacePanel title="Recent Model Requests" subtitle="Redacted metadata from the active session" noPadding>
          <div className="max-h-56 divide-y divide-[#27292E] overflow-y-auto font-mono text-[11px]">
            {diag.recent_usage.map((u, idx) => (
              <div key={idx} className="flex flex-wrap items-center justify-between gap-2 px-5 py-2 text-[#A0A4AD]">
                <span>
                  <span className="text-[#F0F1F3]">{String(u.provider)}</span>/{String(u.model)} · {String(u.task_type)}
                </span>
                <span className="text-[#696E78]">
                  {String(u.status)} · {String(u.latency_ms)} ms · {String(u.total_tokens ?? "—")} tok
                </span>
              </div>
            ))}
          </div>
        </SurfacePanel>
      )}
    </div>
  );
};

export default SettingsPage;
