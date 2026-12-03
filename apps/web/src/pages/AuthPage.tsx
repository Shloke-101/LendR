import { useState } from 'react';
import { ArrowRight, Box, Film, FlaskConical, Image as ImageIcon, Mic, Network } from 'lucide-react';
import { Logo } from '@/components/layout/AppLayout';
import { Alert, Button, Field } from '@/components/ui';
import { endpoints, errorMessage } from '@/lib/api';
import { useSession } from '@/lib/store';
import { cn } from '@/lib/utils';

const STEPS = [
  {
    title: 'Share your idle machine',
    text: 'Install the LendR worker, set your price and limits, and earn credits whenever your computer would otherwise sit idle.',
  },
  {
    title: 'Get work verified, then paid',
    text: 'Every result is checked: re-rendered frames, recomputed images, hidden validation sets. Lenders are paid only for verified work.',
  },
  {
    title: 'Run big jobs on many machines',
    text: 'Encode videos, render animations, process photos or train models across the network, or rent a whole machine by the hour.',
  },
];

const SERVICES = [
  { icon: Film, label: 'Video encoding' },
  { icon: Box, label: '3D rendering' },
  { icon: ImageIcon, label: 'Photo batches' },
  { icon: Mic, label: 'Transcription' },
  { icon: FlaskConical, label: 'Model sweeps' },
  { icon: Network, label: 'Distributed training' },
];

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

export function AuthPage() {
  const signIn = useSession((s) => s.signIn);
  const [mode, setMode] = useState<Mode>('register');
  const [form, setForm] = useState({ full_name: '', email: '', password: '', confirm: '' });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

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
    <div className="flex min-h-screen flex-col bg-bg lg:flex-row">
      <section className="flex flex-1 flex-col justify-between gap-12 border-b border-line px-6 py-8 sm:px-12 lg:border-b-0 lg:border-r lg:py-12">
        <Logo />
        <div className="max-w-xl">
          <p className="font-mono text-xs uppercase tracking-[0.14em] text-muted">Peer-to-peer compute marketplace</p>
          <h1 className="text-display mt-4 font-semibold text-fg">
            Compute capacity,
            <br />
            shared between peers.
          </h1>
          <p className="mt-5 max-w-lg text-base leading-relaxed text-muted">
            LendR is a marketplace for spare computing power. Members lend their idle CPUs and GPUs, earn credits
            for verified work, and spend them to run heavy jobs split across many machines at once.
          </p>
          <div className="mt-6 grid max-w-lg grid-cols-2 gap-2 sm:grid-cols-3">
            {SERVICES.map(({ icon: Icon, label }) => (
              <div key={label} className="flex items-center gap-2 rounded-md border border-line bg-panel/60 px-2.5 py-2 text-xs text-fg">
                <Icon className="h-3.5 w-3.5 text-accent" /> {label}
              </div>
            ))}
          </div>
          <ol className="mt-10 border-t border-line">
            {STEPS.map(({ title, text }, i) => (
              <li key={title} className="grid grid-cols-[2.5rem_1fr] gap-x-4 border-b border-line py-4">
                <span className="pt-0.5 font-mono text-xs text-muted">{String(i + 1).padStart(2, '0')}</span>
                <div>
                  <p className="text-sm font-medium text-fg">{title}</p>
                  <p className="mt-1 text-sm leading-relaxed text-muted">{text}</p>
                </div>
              </li>
            ))}
          </ol>
        </div>
        <p className="hidden max-w-lg text-xs leading-relaxed text-muted lg:block">
          Lender machines run only LendR’s built-in workloads, with tools sandboxed in a container with no network access. Tasks carry parameters, never code.
        </p>
      </section>

      <section className="flex flex-1 items-center justify-center px-6 py-10">
        <div className="w-full max-w-sm">
          <div className="mb-6 flex rounded-md border border-line bg-panel p-1 text-sm">
            {(['register', 'login'] as const).map((m) => (
              <button
                key={m}
                type="button"
                onClick={() => switchMode(m)}
                className={cn('flex-1 rounded py-1.5 transition-colors', mode === m ? 'bg-card text-fg' : 'text-muted hover:text-fg')}
              >
                {m === 'register' ? 'Create account' : 'Sign in'}
              </button>
            ))}
          </div>
          <h2 className="text-lg font-semibold">{mode === 'register' ? 'Create your LendR account' : 'Welcome back'}</h2>
          <p className="mt-1 text-sm text-muted">
            {mode === 'register' ? 'Accounts start at 0 credits. Contribute capacity to earn your first 1,000 and unlock borrowing.' : 'Sign in to manage your machines, jobs and credits.'}
          </p>
          <form onSubmit={submit} className="mt-6 space-y-4" noValidate>
            {mode === 'register' && (
              <Field label="Full name" error={errors.full_name} htmlFor="full_name">
                <input id="full_name" className="input" autoComplete="name" value={form.full_name} onChange={set('full_name')} />
              </Field>
            )}
            <Field label="Email" error={errors.email} htmlFor="email">
              <input id="email" className="input" type="email" autoComplete="email" value={form.email} onChange={set('email')} />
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
            <Button type="submit" className="w-full" loading={busy}>
              {mode === 'register' ? 'Create account' : 'Sign in'} <ArrowRight className="h-4 w-4" />
            </Button>
          </form>
        </div>
      </section>
    </div>
  );
}
