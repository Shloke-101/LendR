import { useState, type FormEvent } from 'react';
import { Activity, ArrowRight, Lock, Mail, ShieldCheck } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { API_BASE_URL, loginUser, registerUser } from '@/lib/api';
import { useAppStore } from '@/store/useAppStore';

export function AuthPage() {
  const { setSession } = useAppStore();
  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const res =
        mode === 'login'
          ? await loginUser(email, password)
          : await registerUser(email, password);
      setSession(res.access_token, res.user);
    } catch (err: unknown) {
      const response = (err as { response?: { status?: number; data?: { detail?: unknown } } })
        ?.response;
      const detail = response?.data?.detail;
      if (!response) {
        // No HTTP response at all: API down, wrong URL, or blocked by CORS.
        setError(
          `Cannot reach the LendR API at ${API_BASE_URL}. Make sure the backend is running (.\\start-backend.ps1).`,
        );
      } else if (typeof detail === 'string') {
        setError(
          response.status === 409 ? `${detail} Use "Sign in instead" below.` : detail,
        );
      } else if (Array.isArray(detail)) {
        // FastAPI validation errors (e.g. password too short, invalid email)
        setError(
          detail
            .map((d: { msg?: string }) => d?.msg?.replace(/^Value error, /, ''))
            .filter(Boolean)
            .join(' '),
        );
      } else {
        setError(`Request failed (HTTP ${response.status}).`);
      }
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-background px-4 py-12">
      <div className="grid w-full max-w-4xl gap-8 lg:grid-cols-2 lg:items-center">
        <div className="space-y-6">
          <div className="inline-flex items-center gap-3 rounded-2xl border border-slate-800 bg-slate-900/60 px-4 py-2">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-gradient-to-br from-blue-500 to-violet-600">
              <Activity className="h-4 w-4 text-white" />
            </div>
            <span className="text-sm font-semibold tracking-tight text-white">
              LendR Distributed Compute
            </span>
          </div>

          <h1 className="text-3xl font-semibold tracking-tight text-white sm:text-4xl">
            LEND idle compute.
            <span className="block bg-gradient-to-r from-blue-400 to-violet-400 bg-clip-text text-transparent">
              EARN points. BORROW capacity.
            </span>
          </h1>

          <p className="text-sm leading-relaxed text-slate-400">
            Connect trusted workstations over outbound authenticated WebSockets, execute
            mathematically verifiable workloads, and earn LendR Points (LP) in an auditable
            ledger.
          </p>

          <div className="flex items-start gap-3 rounded-2xl border border-slate-800/80 bg-[#0c1324]/80 p-4 text-xs text-slate-300">
            <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />
            <div>
              <p className="font-medium text-slate-200">Controlled MVP Execution Policy</p>
              <p className="mt-1 text-slate-400">
                Only strictly allowlisted mathematical tasks run on trusted nodes. Zero
                arbitrary shell commands or untrusted remote scripts.
              </p>
            </div>
          </div>
        </div>

        <Card className="border-slate-800/90">
          <CardHeader>
            <CardTitle className="text-lg">
              {mode === 'login' ? 'Sign in to LendR' : 'Create your LendR account'}
            </CardTitle>
            <CardDescription>
              {mode === 'login'
                ? 'Access your compute nodes, jobs, and LP ledger.'
                : 'Register an account (password minimum 8 characters).'}
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleSubmit} className="space-y-4">
              <div className="space-y-1.5">
                <label className="text-xs font-medium text-slate-300" htmlFor="auth-email">
                  Email
                </label>
                <div className="relative">
                  <Mail className="pointer-events-none absolute left-3 top-3 h-4 w-4 text-slate-500" />
                  <input
                    id="auth-email"
                    type="email"
                    required
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="you@lendr.dev"
                    className="h-10 w-full rounded-xl border border-slate-800 bg-slate-950/70 pl-9 pr-3 text-sm text-slate-100 placeholder:text-slate-500 focus:border-blue-500 focus:outline-none"
                  />
                </div>
              </div>

              <div className="space-y-1.5">
                <label className="text-xs font-medium text-slate-300" htmlFor="auth-password">
                  Password
                </label>
                <div className="relative">
                  <Lock className="pointer-events-none absolute left-3 top-3 h-4 w-4 text-slate-500" />
                  <input
                    id="auth-password"
                    type="password"
                    required
                    minLength={8}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="••••••••"
                    className="h-10 w-full rounded-xl border border-slate-800 bg-slate-950/70 pl-9 pr-3 text-sm text-slate-100 placeholder:text-slate-500 focus:border-blue-500 focus:outline-none"
                  />
                </div>
              </div>

              {error && (
                <div className="rounded-xl border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
                  {error}
                </div>
              )}

              <Button type="submit" className="w-full" disabled={loading}>
                <span>
                  {loading
                    ? 'Authenticating...'
                    : mode === 'login'
                      ? 'Sign In'
                      : 'Create Account'}
                </span>
                <ArrowRight className="h-4 w-4" />
              </Button>
            </form>

            <div className="mt-4 flex items-center justify-between border-t border-slate-800/80 pt-4 text-xs text-slate-400">
              <span>
                {mode === 'login' ? 'New to LendR?' : 'Already have an account?'}
              </span>
              <button
                type="button"
                onClick={() => {
                  setError(null);
                  setMode(mode === 'login' ? 'register' : 'login');
                }}
                className="font-medium text-blue-400 hover:text-blue-300"
              >
                {mode === 'login' ? 'Create account' : 'Sign in instead'}
              </button>
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

