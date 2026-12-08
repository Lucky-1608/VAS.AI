import React, { Suspense, lazy, useState } from "react";
import { Link, Navigate, useNavigate, useSearchParams } from "react-router-dom";
import { ArrowLeft, Eye, EyeOff, Loader2 } from "lucide-react";
import { ApiClientError, api, getSafeRedirectPath } from "../lib/api";
import { useVasStore } from "../stores/useVasStore";
import { VasMark } from "../components/brand/VasMark";
import { VasOrb } from "../components/VasOrb";

const LazyCore = lazy(() =>
  import("../components/intelligence-core/VasIntelligenceCore").then((m) => ({
    default: m.VasIntelligenceCore,
  }))
);

export const LoginPage: React.FC = () => {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const { user, setUser, reducedMotion, webglEnabled } = useVasStore();

  const nextPath = getSafeRedirectPath(searchParams.get("next"), "/app");
  const sessionExpired = searchParams.get("expired") === "1";

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState<"login" | "demo" | null>(null);
  const [error, setError] = useState<string | null>(null);

  if (user) {
    return <Navigate to={nextPath} replace />;
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    const normalizedEmail = email.trim().toLowerCase();
    if (!normalizedEmail || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(normalizedEmail)) {
      setError("Enter a valid email address.");
      return;
    }
    if (!password) {
      setError("Enter your password.");
      return;
    }

    setSubmitting("login");
    try {
      const session = await api.login(normalizedEmail, password);
      setUser(session);
      navigate(nextPath, { replace: true });
    } catch (err) {
      if (err instanceof ApiClientError) {
        if (err.status === 401) {
          setError("Invalid email or password.");
        } else if (err.status === 429) {
          setError("Too many sign-in attempts. Please wait a minute and try again.");
        } else {
          setError(err.message || "Unable to sign in.");
        }
      } else {
        setError("Unable to reach the VAS server. Check your connection and try again.");
      }
    } finally {
      setSubmitting(null);
    }
  };

  const handleTryDemo = async () => {
    setError(null);
    setSubmitting("demo");
    try {
      const session = await api.startDemoSession();
      setUser(session);
      navigate("/app", { replace: true });
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Unable to start a guest demonstration session."
      );
    } finally {
      setSubmitting(null);
    }
  };

  return (
    <div className="min-h-screen bg-[#0B0C0E] text-[#F0F1F3]">
      <div className="grid min-h-screen lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        {/* Left column: Authentication Form */}
        <div className="flex flex-col justify-between px-6 py-8 sm:px-12 lg:px-16">
          <div className="flex items-center justify-between">
            <Link
              to="/"
              className="inline-flex items-center gap-2.5 text-sm text-[#A0A4AD] transition-colors hover:text-[#F0F1F3]"
            >
              <VasMark size={24} />
              <span className="font-mono text-xs font-medium tracking-[0.28em] text-[#F0F1F3]">
                VAS
              </span>
            </Link>
            <Link
              to="/"
              className="inline-flex items-center gap-1.5 text-xs text-[#7C818B] transition-colors hover:text-[#F0F1F3]"
            >
              <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Overview</span>
            </Link>
          </div>

          <div className="mx-auto my-12 w-full max-w-[380px]">
            <div>
              <h1 className="text-[22px] font-medium tracking-[-0.02em] text-[#F0F1F3]">
                Sign in to VAS
              </h1>
              <p className="mt-1.5 text-[13px] leading-relaxed text-[#7C818B]">
                Continue to your workspace, conversations, and specialist agents.
              </p>
            </div>

            {sessionExpired && !error && (
              <div
                role="status"
                className="mt-5 rounded-md border border-[#E1B36A]/30 bg-[#E1B36A]/10 px-3.5 py-2.5 text-xs text-[#E1B36A]"
              >
                Your session expired. Sign in again to continue where you left off.
              </div>
            )}

            <form onSubmit={handleSubmit} noValidate className="mt-6 space-y-4">
              <div>
                <label
                  htmlFor="login-email"
                  className="mb-1.5 block text-xs font-medium text-[#A0A4AD]"
                >
                  Email
                </label>
                <input
                  id="login-email"
                  name="email"
                  type="email"
                  autoComplete="email"
                  autoFocus
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="name@company.com"
                  className="w-full rounded-md border border-[#27292E] bg-[#111214] px-3 py-2.5 text-[13px] text-[#F0F1F3] placeholder-[#525660] transition-colors focus:border-[#525660] focus:outline-none"
                />
              </div>

              <div>
                <label
                  htmlFor="login-password"
                  className="mb-1.5 block text-xs font-medium text-[#A0A4AD]"
                >
                  Password
                </label>
                <div className="relative">
                  <input
                    id="login-password"
                    name="password"
                    type={showPassword ? "text" : "password"}
                    autoComplete="current-password"
                    required
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="Enter your password"
                    className="w-full rounded-md border border-[#27292E] bg-[#111214] py-2.5 pl-3 pr-10 text-[13px] text-[#F0F1F3] placeholder-[#525660] transition-colors focus:border-[#525660] focus:outline-none"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword((v) => !v)}
                    aria-label={showPassword ? "Hide password" : "Show password"}
                    className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded p-1 text-[#7C818B] transition-colors hover:text-[#F0F1F3]"
                  >
                    {showPassword ? (
                      <EyeOff className="h-4 w-4" aria-hidden="true" />
                    ) : (
                      <Eye className="h-4 w-4" aria-hidden="true" />
                    )}
                  </button>
                </div>
              </div>

              {error && (
                <div
                  role="alert"
                  className="rounded-md border border-[#E27D83]/30 bg-[#E27D83]/10 px-3.5 py-2.5 text-xs text-[#E27D83]"
                >
                  {error}
                </div>
              )}

              <button
                type="submit"
                disabled={submitting !== null}
                className="flex w-full items-center justify-center gap-2 rounded-md bg-[#F0F1F3] px-4 py-2.5 text-[13px] font-medium text-[#0B0C0E] transition-opacity hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-45"
              >
                {submitting === "login" && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                <span>{submitting === "login" ? "Signing in..." : "Sign In"}</span>
              </button>
            </form>

            <div className="mt-6 border-t border-[#1D1F24] pt-5">
              <button
                type="button"
                disabled={submitting !== null}
                onClick={() => void handleTryDemo()}
                className="flex w-full items-center justify-center gap-2 rounded-md border border-[#27292E] bg-[#111214] px-4 py-2.5 text-[13px] text-[#D4D7DD] transition-colors hover:border-[#373A40] hover:bg-[#17181B] hover:text-[#F0F1F3] disabled:cursor-not-allowed disabled:opacity-45"
              >
                {submitting === "demo" && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                <span>{submitting === "demo" ? "Starting isolated guest sandbox..." : "Try Demo"}</span>
              </button>
              <p className="mt-2 text-center text-[11px] text-[#696E78]">
                Opens an isolated temporary guest workspace — no account required.
              </p>
            </div>

            <p className="mt-6 text-center text-xs text-[#7C818B]">
              New to VAS?{" "}
              <Link
                to={nextPath !== "/app" ? `/register?next=${encodeURIComponent(nextPath)}` : "/register"}
                className="font-medium text-[#F0F1F3] underline decoration-[#373A40] underline-offset-4 transition-colors hover:decoration-[#9B8AFB]"
              >
                Create an account
              </Link>
            </p>
          </div>

          <div className="text-[11px] text-[#7C818B]">
            Protected by HTTP-only JWT sessions and tenant-level data isolation.
          </div>
        </div>

        {/* Right column: Restrained Intelligence Core Field */}
        <div className="hidden border-l border-[#1A1C21] bg-[#0E0F12] lg:flex lg:flex-col lg:items-center lg:justify-between lg:p-14">
          <div className="flex w-full items-center justify-between font-mono text-[11px] text-[#696E78]">
            <span>THEME 10 · HUMAN-IN-THE-LOOP &amp; SAFE AGENTS</span>
            <span>VAS CORE</span>
          </div>

          <div className="flex flex-col items-center">
            <Suspense fallback={<VasOrb state="idle" size={240} reducedMotion={reducedMotion} />}>
              <LazyCore
                state="idle"
                size={260}
                reducedMotion={reducedMotion}
                webglEnabled={webglEnabled}
              />
            </Suspense>
            <p className="mt-6 max-w-xs text-center text-xs leading-relaxed text-[#7C818B]">
              One central coordinator plans, delegates to specialist agents, verifies outputs, and requests approval before high-impact actions.
            </p>
          </div>

          <div className="grid w-full max-w-sm grid-cols-3 gap-4 border-t border-[#1D1F24] pt-5 font-mono text-[11px] text-[#7C818B]">
            <div>
              <div className="text-[#F0F1F3]">Planner</div>
              <div className="mt-0.5 text-[10px] text-[#696E78]">Task DAG</div>
            </div>
            <div>
              <div className="text-[#F0F1F3]">Specialists</div>
              <div className="mt-0.5 text-[10px] text-[#696E78]">Domain tools</div>
            </div>
            <div>
              <div className="text-[#F0F1F3]">Reviewer</div>
              <div className="mt-0.5 text-[10px] text-[#696E78]">Verification</div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};

export default LoginPage;
