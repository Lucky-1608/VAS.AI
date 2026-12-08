import React from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../lib/api";
import { StatusPill, SurfacePanel } from "../../components/ui/Primitives";

export const SystemMonitorPage: React.FC = () => {
  const { data: events = [] } = useQuery({
    queryKey: ["system", "events"],
    queryFn: () => api.get<Array<Record<string, unknown>>>("/api/v1/events?limit=40"),
    refetchInterval: 10000,
    refetchIntervalInBackground: false,
  });

  const { data: runs = [] } = useQuery({
    queryKey: ["system", "runs"],
    queryFn: () => api.get<Array<Record<string, unknown>>>("/api/v1/runs"),
    refetchInterval: 10000,
    refetchIntervalInBackground: false,
  });

  const { data: invocations = [] } = useQuery({
    queryKey: ["system", "invocations"],
    queryFn: () => api.get<Array<Record<string, unknown>>>("/api/v1/tools/invocations"),
  });

  const avgToolMs =
    invocations.length > 0
      ? Math.round(invocations.reduce((acc, i) => acc + Number(i.duration_ms || 0), 0) / invocations.length)
      : null;

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-[#27292E] pb-4">
        <div>
          <h1 className="text-lg font-medium tracking-tight text-[#F0F1F3]">System Monitor</h1>
          <p className="mt-1 text-xs text-[#696E78]">
            Persisted runtime telemetry, durable runs, and tool execution timings.
          </p>
        </div>

        {/* Restrained inline metrics strip */}
        <div className="flex flex-wrap items-center gap-5 text-xs">
          <div className="flex items-baseline gap-1.5">
            <span className="text-[#696E78]">Runs</span>
            <span className="font-mono text-sm font-medium text-[#F0F1F3]">{runs.length}</span>
          </div>
          <div className="flex items-baseline gap-1.5">
            <span className="text-[#696E78]">Tool calls</span>
            <span className="font-mono text-sm font-medium text-[#F0F1F3]">{invocations.length}</span>
          </div>
          <div className="flex items-baseline gap-1.5">
            <span className="text-[#696E78]">Avg latency</span>
            <span className="font-mono text-sm font-medium text-[#F0F1F3]">
              {avgToolMs !== null ? `${avgToolMs} ms` : "—"}
            </span>
          </div>
          <div className="flex items-baseline gap-1.5">
            <span className="text-[#696E78]">Events</span>
            <span className="font-mono text-sm font-medium text-[#F0F1F3]">{events.length}</span>
          </div>
        </div>
      </div>

      <SurfacePanel
        title="Event Stream"
        subtitle="Lifecycle records emitted across orchestration, policy checks, and tool invocations"
        noPadding
      >
        {events.length === 0 ? (
          <div className="px-5 py-6 text-xs text-[#696E78]">No lifecycle events recorded yet.</div>
        ) : (
          <div className="max-h-72 divide-y divide-[#27292E] overflow-y-auto font-mono text-[11px]">
            {events.map((ev) => (
              <div key={String(ev.event_id)} className="flex flex-wrap items-center justify-between gap-2 px-5 py-2.5">
                <div>
                  <span className="text-[#F0F1F3]">{String(ev.event_type)}</span>{" "}
                  <span className="text-[#696E78]">· {String(ev.actor_role)}</span>
                </div>
                <span className="text-[#696E78]">{String(ev.timestamp_utc).slice(0, 19).replace("T", " ")}</span>
              </div>
            ))}
          </div>
        )}
      </SurfacePanel>

      <SurfacePanel title="Recent Durable Runs" noPadding>
        {runs.length === 0 ? (
          <div className="px-5 py-6 text-xs text-[#696E78]">No durable runs recorded yet.</div>
        ) : (
          <div className="divide-y divide-[#27292E] text-xs">
            {runs.slice(0, 12).map((r) => (
              <div key={String(r.id)} className="flex flex-wrap items-center justify-between gap-2 px-5 py-3">
                <span className="truncate text-[#F0F1F3]">{String(r.final_summary || r.id)}</span>
                <div className="flex items-center gap-2.5">
                  <StatusPill value={String(r.status)} />
                  <StatusPill value={String(r.outcome)} />
                </div>
              </div>
            ))}
          </div>
        )}
      </SurfacePanel>
    </div>
  );
};

export default SystemMonitorPage;
