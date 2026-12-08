import React from "react";

export type CoreState =
  | "idle"
  | "listening"
  | "understanding"
  | "planning"
  | "working"
  | "executing_tools"
  | "collaborating"
  | "awaiting_approval"
  | "verified"
  | "completed"
  | "unverified"
  | "blocked"
  | "canceled"
  | "uncertain"
  | "failed"
  | "error";

const STATE_META: Record<CoreState, { label: string; colorClass: string }> = {
  idle: { label: "Ready", colorClass: "text-[#A0A4AD]" },
  listening: { label: "Listening", colorClass: "text-[#F0F1F3]" },
  understanding: { label: "Understanding", colorClass: "text-[#A89AFC]" },
  planning: { label: "Planning", colorClass: "text-[#A89AFC]" },
  working: { label: "Responding", colorClass: "text-[#A89AFC]" },
  executing_tools: { label: "Executing", colorClass: "text-[#81B4E8]" },
  collaborating: { label: "Collaborating", colorClass: "text-[#A89AFC]" },
  awaiting_approval: { label: "Awaiting Approval", colorClass: "text-[#E1B36A]" },
  verified: { label: "Verified", colorClass: "text-[#70C69B]" },
  completed: { label: "Completed", colorClass: "text-[#70C69B]" },
  unverified: { label: "Unverified", colorClass: "text-[#E1B36A]" },
  blocked: { label: "Blocked", colorClass: "text-[#E27D83]" },
  canceled: { label: "Canceled", colorClass: "text-[#A0A4AD]" },
  uncertain: { label: "Uncertain", colorClass: "text-[#E1B36A]" },
  failed: { label: "Failed", colorClass: "text-[#E27D83]" },
  error: { label: "Error", colorClass: "text-[#E27D83]" },
};

/**
 * Lightweight accessible geometric SVG fallback (rotated orbital ellipses) matching vas-frontend.
 */
export const VasOrb: React.FC<{
  state: CoreState;
  size?: number;
  reducedMotion?: boolean;
  showLabel?: boolean;
}> = ({ state, size = 140, reducedMotion = false, showLabel = false }) => {
  const cfg = STATE_META[state] || STATE_META.idle;

  return (
    <div
      className="inline-flex flex-col items-center gap-2 select-none"
      role="status"
      aria-live="polite"
      aria-label={`VAS Core status: ${cfg.label}`}
    >
      <svg
        width={size}
        height={size}
        viewBox="0 0 200 200"
        aria-hidden="true"
        className={`${cfg.colorClass} ${!reducedMotion && state !== "idle" ? "vas-quiet-breathe" : ""}`}
      >
        {Array.from({ length: 7 }).map((_, i) => (
          <ellipse
            key={i}
            cx="100"
            cy="100"
            rx={70 - i * 4}
            ry={70 - i * 9}
            fill="none"
            stroke="currentColor"
            strokeOpacity={0.14 + i * 0.055}
            strokeWidth="0.9"
            transform={`rotate(${i * 26} 100 100)`}
          />
        ))}
        <circle cx="100" cy="100" r="3.5" fill="currentColor" />
      </svg>
      {showLabel && (
        <span className="font-mono text-[11px] tracking-[0.2em] text-[#7C818B] uppercase">
          {cfg.label}
        </span>
      )}
    </div>
  );
};
