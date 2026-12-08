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

export const RegisterPage: React.FC = () => {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const { user, setUser, reducedMotion, webglEnabled } = useVasStore();

  const nextPath = getSafeRedirectPath(searchParams.get("next"), "/app");

  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [showConfirm, setShowConfirm] = useState(false);
  const [submitting, setSubmitting] = useState<"register" | "demo" | null>(null);
  const [error, setError] = useState<string | null>(null);

  if (user && !user.is_guest) {
    return <Navigate to={nextPath} replace />;
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    const trimmedName = name.trim();
    const normalizedEmail = email.trim().toLowerCase();

    if (trimmedName.length < 2) {
      setError("Enter your name (at least 2 characters).");
      return;
    }
    if (!normalizedEmail || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(normalizedEmail)) {
      setError("Enter a valid email address.");
      return;
    }
    if (password.length < 8) {
      setError("Password must be at least 8 characters.");
      return;
    }
    if (password !== confirmPassword) {
      setError("Passwords do not match.");
      return;
    }

    setSubmitting("register");
    try {
      const session = await api.register(trimmedName, normalizedEmail, password, confirmPassword);
      setUser(session);
      navigate(nextPath, { replace: true });
    } catch (err) {
      if (err instanceof ApiClientError) {
        if (err.status === 409) {
          setError("An account with this email already exists. Try signing in instead.");
        } else if (err.status === 429) {
          setError("Too many registration attempts. Please wait a minute and try again.");
        } else {
          setError(err.message || "Unable to create account.");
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
        {/* Left column: Registration Form */}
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

          <div className="mx-auto my-10 w-full max-w-[380px]">
            <div>
              <h1 className="text-[22px] font-medium tracking-[-0.02em] text-[#F0F1F3]">
                Create your VAS workspace
              </h1>
              <p className="mt-1.5 text-[13px] leading-relaxed text-[#7C818B]">
                Each account receives an isolated personal workspace with scoped conversation history and memory.
              </p>
            </div>

            <form onSubmit={handleSubmit} noValidate className="mt-6 space-y-3.5">
              <div>
                <label
                  htmlFor="register-name"
                  className="mb-1.5 block text-xs font-medium text-[#A0A4AD]"
                >
                  Name
                </label>
                <input
                  id="register-name"
                  name="name"
                  type="text"
                  autoComplete="name"
                  autoFocus
                  required
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="Alex Rivera"
                  className="w-full rounded-md border border-[#27292E] bg-[#111214] px-3 py-2.5 text-[13px] text-[#F0F1F3] placeholder-[#525660] transition-colors focus:border-[#525660] focus:outline-none"
                />
              </div>

              <div>
                <label
                  htmlFor="register-email"
                  className="mb-1.5 block text-xs font-medium text-[#A0A4AD]"
                >
                  Email
                </label>
                <input
                  id="register-email"
                  name="email"
                  type="email"
                  autoComplete="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="name@company.com"
                  className="w-full rounded-md border border-[#27292E] bg-[#111214] px-3 py-2.5 text-[13px] text-[#F0F1F3] placeholder-[#525660] transition-colors focus:border-[#525660] focus:outline-none"
                />
              </div>

              <div>
                <label
                  htmlFor="register-password"
                  className="mb-1.5 block text-xs font-medium text-[#A0A4AD]"
                >
                  Password
                </label>
                <div className="relative">
                  <input
                    id="register-password"
                    name="password"
                    type={showPassword ? "text" : "password"}
                    autoComplete="new-password"
                    required
                    minLength={8}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="At least 8 characters"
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

              <div>
                <label
                  htmlFor="register-confirm"
                  className="mb-1.5 block text-xs font-medium text-[#A0A4AD]"
                >
                  Confirm password
                </label>
                <div className="relative">
                  <input
                    id="register-confirm"
                    name="confirmPassword"
                    type={showConfirm ? "text" : "password"}
                    autoComplete="new-password"
                    required
                    value={confirmPassword}
                    onChange={(e) => setConfirmPassword(e.target.value)}
                    placeholder="Re-enter password"
                    className="w-full rounded-md border border-[#27292E] bg-[#111214] py-2.5 pl-3 pr-10 text-[13px] text-[#F0F1F3] placeholder-[#525660] transition-colors focus:border-[#525660] focus:outline-none"
                  />
                  <button
                    type="button"
                    onClick={() => setShowConfirm((v) => !v)}
                    aria-label={showConfirm ? "Hide confirmation password" : "Show confirmation password"}
                    className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded p-1 text-[#7C818B] transition-colors hover:text-[#F0F1F3]"
                  >
                    {showConfirm ? (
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
                {submitting === "register" && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                <span>{submitting === "register" ? "Creating workspace..." : "Create Account"}</span>
              </button>
            </form>

            <div className="mt-5 border-t border-[#1D1F24] pt-4">
              <button
                type="button"
                disabled={submitting !== null}
                onClick={() => void handleTryDemo()}
                className="flex w-full items-center justify-center gap-2 rounded-md border border-[#27292E] bg-[#111214] px-4 py-2 text-[13px] text-[#D4D7DD] transition-colors hover:border-[#373A40] hover:bg-[#17181B] hover:text-[#F0F1F3] disabled:cursor-not-allowed disabled:opacity-45"
              >
                {submitting === "demo" && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                <span>{submitting === "demo" ? "Starting guest sandbox..." : "Or try guest demo"}</span>
              </button>
            </div>

            <p className="mt-5 text-center text-xs text-[#7C818B]">
              Already have an account?{" "}
              <Link
                to={nextPath !== "/app" ? `/login?next=${encodeURIComponent(nextPath)}` : "/login"}
                className="font-medium text-[#F0F1F3] underline decoration-[#373A40] underline-offset-4 transition-colors hover:decoration-[#9B8AFB]"
              >
                Sign in
              </Link>
            </p>
          </div>

          <div className="text-[11px] text-[#7C818B]">
            Passwords are hashed with Argon2id. No third-party trackers.
          </div>
        </div>

        {/* Right column: Restrained Intelligence Core Field */}
        <div className="hidden border-l border-[#1A1C21] bg-[#0E0F12] lg:flex lg:flex-col lg:items-center lg:justify-between lg:p-14">
          <div className="flex w-full items-center justify-between font-mono text-[11px] text-[#696E78]">
            <span>ISOLATED WORKSPACE</span>
            <span>VAS CORE</span>
          </div>

          <div className="flex flex-col items-center">
            <Suspense fallback={<VasOrb state="planning" size={240} reducedMotion={reducedMotion} />}>
              <LazyCore
                state="planning"
                size={260}
                reducedMotion={reducedMotion}
                webglEnabled={webglEnabled}
              />
            </Suspense>
            <p className="mt-6 max-w-xs text-center text-xs leading-relaxed text-[#7C818B]">
              Every goal produces a visible plan, tool trace, specialist handoff, and verification receipt scoped strictly to your account.
            </p>
          </div>

          <div className="grid w-full max-w-sm grid-cols-3 gap-4 border-t border-[#1D1F24] pt-5 font-mono text-[11px] text-[#7C818B]">
            <div>
              <div className="text-[#F0F1F3]">Argon2id</div>
              <div className="mt-0.5 text-[10px] text-[#696E78]">Password hash</div>
            </div>
            <div>
              <div className="text-[#F0F1F3]">HttpOnly</div>
              <div className="mt-0.5 text-[10px] text-[#696E78]">JWT cookies</div>
            </div>
            <div>
              <div className="text-[#F0F1F3]">Tenant</div>
              <div className="mt-0.5 text-[10px] text-[#696E78]">Scoped data</div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};

export default RegisterPage;
