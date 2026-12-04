import { useEffect, useState } from 'react';
import { ArrowRight, ShieldCheck } from 'lucide-react';
import { Logo } from '@/components/layout/AppLayout';
import { Alert, Button, Field } from '@/components/ui';
import { endpoints, errorMessage } from '@/lib/api';
import { SITE } from '@/lib/site';
import { useSession } from '@/lib/store';
import { cn } from '@/lib/utils';

type Mode = 'login' | 'register';

export function validateRegistration(v: { full_name: string; email: string; password: string; confirm: string }) {
  const errors: Record<string, string> = {};
  if (v.full_name.trim().length < 2) errors.full_name = 'Enter your full name.';
  if (!/^\S+@\S+\.\S+$/.test(v.email.trim())) errors.email = 'Enter a valid email address.';
  if (v.password.length < 8) errors.password = 'Use at least 8 characters.';
  else if (!/[A-Za-z]/.test(v.password) || !/\d/.test(v.password)) errors.password = 'Include at least one letter and one number.';
  if (v.confirm !== v.password) errors.confirm = 'Passwords do not match.';
  return errors;
}

const STEPS = [
  { n: '01', title: 'Lend', text: 'Run the worker on an idle machine. It only executes LendR’s built-in, sandboxed workloads.' },
  { n: '02', title: 'Earn', text: 'Every task is verified before you are paid. 1,000 credits unlocks borrowing.' },
  { n: '03', title: 'Borrow', text: 'Encode, render, transcribe or train across many machines at once.' },
];

/**
 * A 12×6 grid of "machines". Cells light up on staggered, deterministic delays, which reads
 * as jobs being scheduled across a cluster without being busy or distracting.
 */
function ClusterViz() {
  const cols = 12;
  const rows = 6;
  return (
    <div className="grid gap-1.5" style={{ gridTemplateColumns: `repeat(${cols}, minmax(0, 1fr))` }} aria-hidden>
      {Array.from({ length: cols * rows }, (_, i) => {
        // Cheap hash so the pattern looks random but is stable between renders.
        const r = (n: number) => {
          const x = Math.sin(n * 12.9898 + 78.233) * 43758.5453;
          return x - Math.floor(x);
        };
        const active = r(i) < 0.3;
        return (
          <span
            key={i}
            className={cn('aspect-square rounded-[3px] border border-line bg-card', active && 'cluster-node')}
            style={active ? { animationDelay: `${(r(i + 101) * 6).toFixed(2)}s`, animationDuration: `${(3 + r(i + 202) * 3).toFixed(2)}s` } : undefined}
          />
        );
      })}
    </div>
  );
}

export function AuthPage() {
  const signIn = useSession((s) => s.signIn);
  const [mode, setMode] = useState<Mode>('register');
  const [form, setForm] = useState({ full_name: '', email: '', password: '', confirm: '' });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    document.title = `${mode === 'register' ? 'Sign up' : 'Log in'} · ${SITE.name}`;
  }, [mode]);

  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) => {
    setForm({ ...form, [k]: e.target.value });
    setErrors({ ...errors, [k]: '' });
  };

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (mode === 'register') {
      const v = validateRegistration(form);
      setErrors(v);
      if (Object.keys(v).length) return;
    } else if (!form.email || !form.password) {
      setError('Enter your email and password.');
      return;
    }
    setBusy(true);
    try {
      const res =
        mode === 'register'
          ? await endpoints.register({ full_name: form.full_name, email: form.email, password: form.password, confirm_password: form.confirm })
          : await endpoints.login({ email: form.email, password: form.password });
      await signIn(res.access_token);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const switchMode = (m: Mode) => {
    setMode(m);
    setErrors({});
    setError(null);
  };

  return (
    <div className="relative min-h-screen overflow-hidden bg-bg text-fg">
      <div className="bg-grid pointer-events-none absolute inset-0" aria-hidden />

      <div className="relative mx-auto flex min-h-screen max-w-6xl flex-col px-6 sm:px-10">
        <header className="animate-fade flex h-16 items-center justify-between">
          <Logo />
          <a href={SITE.repoUrl} target="_blank" rel="noreferrer" className="text-xs text-muted transition-colors duration-fast hover:text-fg">
            GitHub ↗
          </a>
        </header>

        <main className="grid flex-1 items-center gap-14 py-12 lg:grid-cols-[1.15fr_1fr] lg:gap-20">
          <section className="stagger max-w-xl">
            <p className="eyebrow inline-flex items-center gap-2">
              <span className="live-dot !h-1.5 !w-1.5 text-success" /> {SITE.tagline}
            </p>
            <h1 className="mt-5 text-4xl font-semibold leading-[1.05] tracking-[-0.035em] sm:text-5xl">
              Spare compute,
              <br />
              <span className="text-muted">shared between peers.</span>
            </h1>
            <p className="mt-5 max-w-md text-[15px] leading-relaxed text-muted">
              Lend your idle machine to earn credits, then spend credits running heavy jobs split across the network.
            </p>

            <div className="mt-10 rounded-xl border border-line bg-panel/70 p-4 backdrop-blur-sm">
              <div className="mb-3 flex items-center justify-between">
                <span className="eyebrow">Network activity</span>
                <span className="font-mono text-2xs text-subtle">live</span>
              </div>
              <ClusterViz />
            </div>

            <ol className="mt-8 grid gap-6 sm:grid-cols-3">
              {STEPS.map((s) => (
                <li key={s.n}>
                  <p className="font-mono text-2xs text-subtle">{s.n}</p>
                  <p className="mt-1.5 text-sm font-medium">{s.title}</p>
                  <p className="mt-1 text-xs leading-relaxed text-muted">{s.text}</p>
                </li>
              ))}
            </ol>
          </section>

          <section className="animate-enter w-full max-w-sm justify-self-center lg:justify-self-end" style={{ animationDelay: '120ms' }}>
            <div className="card p-6 shadow-pop sm:p-7">
              <div className="mb-6 grid grid-cols-2 rounded-md border border-line bg-bg p-0.5 text-sm" role="tablist">
                {(['register', 'login'] as const).map((m) => (
                  <button
                    key={m}
                    type="button"
                    role="tab"
                    aria-selected={mode === m}
                    onClick={() => switchMode(m)}
                    className={cn(
                      'h-8 rounded-[5px] transition-colors duration-base ease-out',
                      mode === m ? 'bg-card-hover text-fg shadow-sm' : 'text-muted hover:text-fg',
                    )}
                  >
                    {m === 'register' ? 'Create account' : 'Log in'}
                  </button>
                ))}
              </div>

              <h2 className="text-lg font-semibold tracking-tight">{mode === 'register' ? 'Sign up' : 'Log in'}</h2>
              <p className="mt-1 text-sm text-muted">
                {mode === 'register' ? 'Accounts start at 0 credits. Lend a machine to earn your first.' : 'Welcome back. Pick up where you left off.'}
              </p>

              <form key={mode} onSubmit={submit} className="animate-fade mt-6 space-y-4" noValidate>
                {mode === 'register' && (
                  <Field label="Name" error={errors.full_name} htmlFor="full_name">
                    <input id="full_name" className="input" autoComplete="name" placeholder="Ada Lovelace" value={form.full_name} onChange={set('full_name')} />
                  </Field>
                )}
                <Field label="Email" error={errors.email} htmlFor="email">
                  <input id="email" className="input" type="email" autoComplete="email" placeholder="you@example.com" value={form.email} onChange={set('email')} />
                </Field>
                <Field label="Password" error={errors.password} hint={mode === 'register' ? 'At least 8 characters, with a letter and a number.' : undefined} htmlFor="password">
                  <input id="password" className="input" type="password" autoComplete={mode === 'register' ? 'new-password' : 'current-password'} value={form.password} onChange={set('password')} />
                </Field>
                {mode === 'register' && (
                  <Field label="Confirm password" error={errors.confirm} htmlFor="confirm">
                    <input id="confirm" className="input" type="password" autoComplete="new-password" value={form.confirm} onChange={set('confirm')} />
                  </Field>
                )}
                {error && <Alert tone="error">{error}</Alert>}
                <Button type="submit" className="group w-full" loading={busy}>
                  {mode === 'register' ? 'Create account' : 'Log in'}
                  {!busy && <ArrowRight className="h-4 w-4 transition-transform duration-base ease-out group-hover:translate-x-0.5" />}
                </Button>
              </form>

              <p className="mt-6 flex items-start gap-2 border-t border-line pt-4 text-xs leading-relaxed text-subtle">
                <ShieldCheck className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                Lender machines never run arbitrary code. Tasks carry parameters only, executed in a network-isolated sandbox.
              </p>
            </div>
          </section>
        </main>

        <footer className="flex flex-col gap-2 border-t border-line py-5 text-2xs text-subtle sm:flex-row sm:items-center sm:justify-between">
          <span>
            © {SITE.year} {SITE.name}. Designed and engineered by{' '}
            <a href={SITE.authorUrl} target="_blank" rel="noreferrer" className="text-muted transition-colors duration-fast hover:text-fg">
              {SITE.author}
            </a>
            , an independent student project.
          </span>
          <span className="font-mono">v{SITE.version}</span>
        </footer>
      </div>
    </div>
  );
}
