import React from "react";
import { StatusPill } from "./ui/Primitives";

interface ErrorBoundaryState {
  hasError: boolean;
  message: string;
}

export class ErrorBoundary extends React.Component<
  { children: React.ReactNode },
  ErrorBoundaryState
> {
  constructor(props: { children: React.ReactNode }) {
    super(props);
    this.state = { hasError: false, message: "" };
  }

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return { hasError: true, message: error.message || "Unexpected rendering failure" };
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="rounded-lg border border-[#E27D83]/30 bg-[#111214] p-6 text-[#F0F1F3]">
          <h2 className="text-sm font-medium text-[#E27D83]">Workspace failed to render</h2>
          <p className="mt-1.5 text-xs text-[#A0A4AD]">{this.state.message}</p>
          <button
            type="button"
            onClick={() => this.setState({ hasError: false, message: "" })}
            className="mt-4 rounded-md border border-[#373A40] bg-[#17181B] px-3 py-1.5 text-xs font-medium text-[#F0F1F3] transition-colors hover:bg-[#202126]"
          >
            Reload view
          </button>
        </div>
      );
    }
    return this.props.children;
  }
}

export const StatusBadge: React.FC<{ value: string }> = ({ value }) => (
  <StatusPill value={value} />
);

export const Panel: React.FC<{
  title: string;
  subtitle?: string;
  action?: React.ReactNode;
  children: React.ReactNode;
}> = ({ title, subtitle, action, children }) => (
  <section className="rounded-lg border border-[#27292E] bg-[#111214]">
    <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[#27292E] px-5 py-3.5">
      <div>
        <h3 className="text-[13px] font-medium text-[#F0F1F3]">{title}</h3>
        {subtitle && <p className="mt-0.5 text-xs text-[#696E78]">{subtitle}</p>}
      </div>
      {action}
    </div>
    <div className="p-5">{children}</div>
  </section>
);
