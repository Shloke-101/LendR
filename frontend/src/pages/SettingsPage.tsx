import { useEffect, useState } from 'react';
import { Alert, Badge, Button, Card, CardHeader, ErrorState, Field, LoadingBlock, PageHeader, Toggle } from '@/components/ui';
import { useApi } from '@/hooks/useApi';
import { endpoints, errorMessage } from '@/lib/api';
import { credits, date } from '@/lib/format';
import { SITE } from '@/lib/site';
import { toast, useSession } from '@/lib/store';

function ProfileCard() {
  const { profile, refreshProfile } = useSession();
  const [name, setName] = useState(profile?.full_name ?? '');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => setName(profile?.full_name ?? ''), [profile?.full_name]);
  if (!profile) return null;

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    if (name.trim().length < 2) {
      setError('Full name must be at least 2 characters.');
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await endpoints.updateMe(name.trim());
      await refreshProfile();
      toast.success('Profile updated.');
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card>
      <CardHeader title="Profile" />
      <div className="grid gap-6 p-5 md:grid-cols-2">
        <form onSubmit={save} className="space-y-4">
          <Field label="Full name" htmlFor="name">
            <input id="name" className="input" value={name} onChange={(e) => setName(e.target.value)} maxLength={120} />
          </Field>
          <Field label="Email" htmlFor="email">
            <input id="email" className="input" value={profile.email} disabled />
          </Field>
          {error && <Alert tone="error">{error}</Alert>}
          <Button type="submit" loading={busy} disabled={name.trim() === profile.full_name}>Save changes</Button>
        </form>
        <dl className="space-y-2.5 text-sm">
          {[
            ['User ID', <span key="id" className="font-mono text-xs">{profile.id}</span>],
            ['Registered', date(profile.created_at)],
            ['Available credits', credits(profile.available_credits)],
            ['Lifetime credits earned', credits(profile.lifetime_earned)],
            [
              'Marketplace access',
              profile.borrow_unlocked ? (
                <Badge key="b" tone="success">Unlocked {date(profile.borrow_unlocked_at)}</Badge>
              ) : (
                <Badge key="b">Locked · {credits(Math.max(0, profile.unlock_threshold - profile.lifetime_earned))} to go</Badge>
              ),
            ],
          ].map(([k, v]) => (
            <div key={String(k)} className="flex items-center justify-between gap-4 border-b border-line/60 pb-2.5">
              <dt className="text-muted">{k}</dt>
              <dd className="text-right">{v}</dd>
            </div>
          ))}
        </dl>
      </div>
    </Card>
  );
}

function PasswordCard() {
  const [form, setForm] = useState({ current: '', next: '', confirm: '' });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    if (form.next.length < 8 || !/[A-Za-z]/.test(form.next) || !/\d/.test(form.next)) {
      setError('New password needs at least 8 characters, with a letter and a number.');
      return;
    }
    if (form.next !== form.confirm) {
      setError('Passwords do not match.');
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await endpoints.changePassword({ current_password: form.current, new_password: form.next, confirm_password: form.confirm });
      setForm({ current: '', next: '', confirm: '' });
      toast.success('Password changed.');
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card>
      <CardHeader title="Password" />
      <form onSubmit={save} className="grid gap-4 p-5 md:grid-cols-3">
        <Field label="Current password" htmlFor="cur"><input id="cur" type="password" autoComplete="current-password" className="input" value={form.current} onChange={(e) => setForm({ ...form, current: e.target.value })} /></Field>
        <Field label="New password" htmlFor="new"><input id="new" type="password" autoComplete="new-password" className="input" value={form.next} onChange={(e) => setForm({ ...form, next: e.target.value })} /></Field>
        <Field label="Confirm new password" htmlFor="conf"><input id="conf" type="password" autoComplete="new-password" className="input" value={form.confirm} onChange={(e) => setForm({ ...form, confirm: e.target.value })} /></Field>
        <div className="flex items-center gap-3 md:col-span-3">
          <Button type="submit" variant="secondary" loading={busy} disabled={!form.current || !form.next}>Change password</Button>
          {error && <p className="text-sm text-danger">{error}</p>}
        </div>
      </form>
    </Card>
  );
}

function LimitsCard() {
  const { data, error, loading, reload } = useApi(endpoints.settings);
  const [cpu, setCpu] = useState(80);
  const [ram, setRam] = useState(90);
  const [battery, setBattery] = useState(true);
  const [busy, setBusy] = useState(false);
  const [loaded, setLoaded] = useState(false);

  useEffect(() => {
    if (data && !loaded) {
      setCpu(data.max_cpu_percent);
      setRam(data.max_ram_percent);
      setBattery(data.battery_restrictions);
      setLoaded(true);
    }
  }, [data, loaded]);

  const save = async () => {
    setBusy(true);
    try {
      await endpoints.saveSettings({ max_cpu_percent: cpu, max_ram_percent: ram, battery_restrictions: battery });
      toast.success('Limits saved and sent to your connected machines.');
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card>
      <CardHeader title="Limits" description="Your machines stop taking work above these." />
      {loading ? (
        <LoadingBlock />
      ) : error ? (
        <ErrorState message={error} onRetry={reload} />
      ) : (
        <div className="space-y-5 p-5">
          {[
            ['Max CPU usage', cpu, setCpu, 10, 100] as const,
            ['Max RAM usage', ram, setRam, 10, 95] as const,
          ].map(([label, value, setter, min, max]) => (
            <div key={label}>
              <div className="mb-2 flex justify-between text-sm"><span className="text-muted">{label}</span><span className="tabular-nums">{value}%</span></div>
              <input type="range" min={min} max={max} value={value} onChange={(e) => setter(Number(e.target.value))} className="w-full accent-accent" aria-label={label} />
            </div>
          ))}
          <div className="flex items-center justify-between gap-4">
            <div>
              <p className="text-sm">Pause on low battery</p>
              <p className="text-xs text-muted">Decline tasks on battery power below 25%.</p>
            </div>
            <Toggle label="Pause on low battery" checked={battery} onChange={setBattery} />
          </div>
          <Button onClick={save} loading={busy}>Save limits</Button>
        </div>
      )}
    </Card>
  );
}

function AboutCard() {
  const rows: [string, React.ReactNode][] = [
    ['Version', <span className="font-mono">v{SITE.version}</span>],
    ['Source code', <a href={SITE.repoUrl} target="_blank" rel="noreferrer" className="link">github.com/Shloke-101/LendR</a>],
    ['Feedback', <a href={SITE.issuesUrl} target="_blank" rel="noreferrer" className="link">Open an issue</a>],
  ];
  return (
    <Card>
      <CardHeader title="About LendR" />
      <div className="grid gap-6 p-5 lg:grid-cols-[1.2fr_1fr]">
        <div>
          <p className="text-sm leading-relaxed text-muted">
            LendR is designed, built and maintained by{' '}
            <a href={SITE.authorUrl} target="_blank" rel="noreferrer" className="link">{SITE.author}</a>, a student developer, as an
            independent project. Everything here, from the scheduler and verification pipeline to the worker agent and this
            dashboard, is written and run by one person.
          </p>
          <p className="mt-3 text-sm leading-relaxed text-muted">Bug reports and suggestions are always welcome.</p>
        </div>
        <dl className="divide-y divide-line text-sm">
          {rows.map(([k, v]) => (
            <div key={k} className="flex items-center justify-between gap-4 py-2 first:pt-0">
              <dt className="text-muted">{k}</dt>
              <dd className="text-fg">{v}</dd>
            </div>
          ))}
        </dl>
      </div>
    </Card>
  );
}

export function SettingsPage() {
  return (
    <div className="space-y-6">
      <PageHeader title="Settings" />
      <ProfileCard />
      <LimitsCard />
      <PasswordCard />
      <AboutCard />
    </div>
  );
}
