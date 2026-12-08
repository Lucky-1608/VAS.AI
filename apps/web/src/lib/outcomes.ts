import type { CoreState } from "../components/VasOrb";

export function coreStateForOutcome(value: unknown): CoreState {
  switch (value) {
    case "verified": return "verified";
    case "done": case "completed": return "completed";
    case "running": case "pending": case "queued": return "executing_tools";
    case "awaiting_approval": return "awaiting_approval";
    case "failed": case "error": return "failed";
    case "blocked": case "rejected": case "forbidden": return "blocked";
    case "canceled": return "canceled";
    case "uncertain": return "uncertain";
    default: return "unverified";
  }
}

export function isRunTerminal(status: unknown): boolean {
  return ["done", "completed", "failed", "blocked", "canceled", "uncertain"].includes(String(status));
}

export function coreStateForRun(run: Record<string, unknown>): CoreState {
  if (!isRunTerminal(run.status)) return coreStateForOutcome(run.status);
  if (run.status === "canceled" || run.status === "failed" || run.status === "blocked") return coreStateForOutcome(run.status);
  return coreStateForOutcome(run.outcome || run.status);
}
