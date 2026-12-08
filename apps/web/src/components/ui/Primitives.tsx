import React from "react";

const HUMAN_LABELS: Record<string, string> = {
  reasoning_agent: "Reasoning",
  deterministic_service: "Service",
  awaiting_approval: "Awaiting approval",
  needs_clarification: "Clarification needed",
  reviewed_readonly: "Read-only review",
  verified: "Verified",
  unverified: "Unverified",
  uncertain: "Uncertain",
  degraded: "Degraded",
  completed: "Completed",
  processed: "Processed",
  escalated: "Escalated",
  pending: "Pending",
  approved: "Approved",
  rejected: "Rejected",
  blocked: "Blocked",
  failed: "Failed",
  canceled: "Canceled",
  running: "Running",
  done: "Done",
  low: "Low risk",
  medium: "Medium risk",
  high: "High risk",
  forbidden: "Forbidden",
  fixture: "Fixture",
  ok: "Connected",
  connected: "Connected",
  offline: "Offline",
  unreachable: "Unreachable",
  unconfigured: "Unconfigured",
  fallback: "Fallback active",
  loading: "Checking…",
  disabled: "Disabled",
};

/**
 * Restrained Linear-style inline status indicator (dot + crisp label, never loud neon pills).
 */
export const StatusPill: React.FC<{ value: string }> = ({ value }) => {
  const v = value.toLowerCase();
  let dot = "bg-[#696E78]";
  let text = "text-[#A0A4AD]";

  if (["verified", "done", "completed", "processed", "approved", "accept", "ok", "connected", "low", "ready"].includes(v)) {
    dot = "bg-[#70C69B]";
    text = "text-[#70C69B]";
  } else if (["awaiting_approval", "pending", "escalated", "revise", "medium", "partial", "needs_clarification", "unconfigured", "fallback", "unverified", "uncertain", "degraded"].includes(v)) {
    dot = "bg-[#E1B36A]";
    text = "text-[#E1B36A]";
  } else if (["blocked", "failed", "rejected", "forbidden", "high", "critical", "canceled", "error", "unreachable"].includes(v)) {
    dot = "bg-[#E27D83]";
    text = "text-[#E27D83]";
  } else if (v.startsWith("mode:") || ["running", "active", "scheduled", "reasoning_agent", "collaborating"].includes(v)) {
    dot = "bg-[#9B8AFB]";
    text = "text-[#9B8AFB]";
  } else if (["deterministic_service", "fixture"].includes(v)) {
    dot = "bg-[#81B4E8]";
    text = "text-[#81B4E8]";
  }

  const rawMode = v.startsWith("mode:") ? v.slice(5).replace(/_/g, " ") : "";
  const label = rawMode
    ? rawMode.charAt(0).toUpperCase() + rawMode.slice(1)
    : HUMAN_LABELS[v] || value;

  return (
    <span className={`inline-flex items-center gap-1.5 text-xs font-medium ${text}`}>
      <span className={`h-1.5 w-1.5 shrink-0 rounded-full ${dot}`} aria-hidden="true" />
      <span>{label}</span>
    </span>
  );
};

/**
 * Quiet structural section container using subtle hairline dividers rather than nested SaaS cards.
 */
export const SurfacePanel: React.FC<{
  title: string;
  subtitle?: string;
  action?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
  noPadding?: boolean;
}> = ({ title, subtitle, action, children, className = "", noPadding = false }) => (
  <section className={`rounded-lg border border-[#27292E] bg-[#111214] ${className}`}>
    <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[#27292E] px-5 py-3.5">
      <div>
        <h3 className="text-[13px] font-medium text-[#F0F1F3]">{title}</h3>
        {subtitle && <p className="mt-0.5 text-xs text-[#696E78]">{subtitle}</p>}
      </div>
      {action}
    </div>
    <div className={noPadding ? "" : "p-5"}>{children}</div>
  </section>
);

export const EmptyState: React.FC<{
  title: string;
  description: string;
  action?: React.ReactNode;
}> = ({ title, description, action }) => (
  <div className="flex flex-col items-center justify-center rounded-lg border border-dashed border-[#27292E] bg-[#0B0C0E]/60 px-6 py-9 text-center">
    <p className="text-sm font-medium text-[#F0F1F3]">{title}</p>
    <p className="mt-1 max-w-md text-xs text-[#696E78]">{description}</p>
    {action && <div className="mt-4">{action}</div>}
  </div>
);

export const WorkspaceSkeleton: React.FC = () => (
  <div className="space-y-4" aria-busy="true" aria-label="Loading workspace">
    <div className="h-16 animate-pulse rounded-lg border border-[#27292E] bg-[#111214]" />
    <div className="h-56 animate-pulse rounded-lg border border-[#27292E] bg-[#111214]" />
  </div>
);
