import React, { useEffect, useState } from "react";
import { Link, useNavigate, useLocation } from "react-router-dom";
import { useAuth } from "@/context/AuthContext";
import { authService } from "@/services/authService";
import { Input } from "@/components/ui/Input";
import { Button } from "@/components/ui/Button";
import { Database, AlertCircle, ArrowRight, ShieldCheck, KeyRound } from "lucide-react";

export const Login: React.FC = () => {
  const { login, demoLogin } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [isDemoLoading, setIsDemoLoading] = useState(false);
  const [oidcEnabled, setOidcEnabled] = useState(false);

  useEffect(() => {
    authService.getOidcConfig().then((cfg) => setOidcEnabled(Boolean(cfg.enabled)));
  }, []);

  const from = (location.state as any)?.from?.pathname || "/";

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setIsLoading(true);

    try {
      await login({ email, password });
      navigate(from, { replace: true });
    } catch (err: any) {
      setError(err?.message || "Invalid email or password");
    } finally {
      setIsLoading(false);
    }
  };

  const handleDemoSignIn = async () => {
    setError(null);
    setIsDemoLoading(true);
    try {
      await demoLogin();
      navigate(from, { replace: true });
    } catch (err: any) {
      setError(err?.message || "Demo workspace sign-in is currently unavailable.");
    } finally {
      setIsDemoLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-slate-100 flex flex-col justify-center items-center p-4">
      <div className="w-full max-w-md bg-white rounded-2xl shadow-xl border border-slate-200/80 p-8">
        <div className="text-center mb-8">
          <div className="inline-flex items-center justify-center w-12 h-12 rounded-xl bg-navy-950 text-blue-500 shadow-md mb-4">
            <Database className="w-6 h-6 text-blue-400" />
          </div>
          <h1 className="text-xl font-bold text-slate-900 tracking-tight">
            Engineering Intelligence Platform
          </h1>
          <p className="text-xs text-slate-500 mt-1">
            Cited incident intelligence over postmortems, runbooks, and architecture records.
          </p>
        </div>

        {error && (
          <div className="mb-6 p-3 rounded-lg bg-rose-50 border border-rose-200 flex items-start gap-2.5 text-xs text-rose-700">
            <AlertCircle className="w-4 h-4 text-rose-500 shrink-0 mt-0.5" />
            <span>{error}</span>
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4">
          <Input
            label="Work Email"
            type="email"
            placeholder="engineer@enterprise.io"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            required
            autoFocus
          />

          <Input
            label="Password"
            type="password"
            placeholder="••••••••••••"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
          />

          <Button type="submit" className="w-full mt-2" size="lg" isLoading={isLoading}>
            Sign In to Workspace
          </Button>
          {oidcEnabled && (
            <Button
              type="button"
              variant="secondary"
              className="w-full mt-2"
              onClick={async () => {
                try {
                  const res = await authService.startOidcLogin();
                  window.location.href = res.authorize_url;
                } catch (err: any) {
                  setError(err?.message || "OIDC SSO unavailable");
                }
              }}
            >
              <KeyRound className="w-4 h-4 mr-2 text-blue-600" />
              Continue with Enterprise OIDC SSO
            </Button>
          )}
        </form>

        {/* Server-side one-click demo access — zero passwords in frontend bundle */}
        <div className="mt-6 pt-6 border-t border-slate-100">
          <p className="text-[11px] font-semibold text-slate-400 uppercase tracking-wider mb-2.5 text-center">
            Instant Demo Access (Synthetic Data)
          </p>
          <Button
            type="button"
            variant="secondary"
            className="w-full"
            isLoading={isDemoLoading}
            onClick={handleDemoSignIn}
          >
            <ShieldCheck className="w-4 h-4 mr-2 text-blue-600" />
            Explore Demo Workspace
            <ArrowRight className="w-3.5 h-3.5 ml-auto text-slate-400" />
          </Button>
          <p className="text-[10px] text-slate-400 mt-2 text-center">
            Uses a server-side seeded workspace. No password is stored in the browser.
          </p>
        </div>

        <p className="text-center text-xs text-slate-500 mt-6">
          Don't have an account?{" "}
          <Link to="/register" className="text-blue-600 hover:underline font-medium">
            Create workspace
          </Link>
        </p>
      </div>
    </div>
  );
};

export default Login;
