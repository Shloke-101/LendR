import { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { Alert, Button, Card, CardHeader, Field, Toggle } from '@/components/ui';
import { useApi } from '@/hooks/useApi';
import { endpoints, errorMessage, type Machine } from '@/lib/api';
import { credits, money, rate } from '@/lib/format';
import { toast, useSession } from '@/lib/store';
import { cn } from '@/lib/utils';

/** The owner's marketplace settings for one machine: price, rentals, audience, services. */
export function ListingCard({ machine, onSaved }: { machine: Machine; onSaved: () => void }) {
  const bump = useSession((s) => s.bump);
  const workloads = useApi(endpoints.workloads);
  const circles = useApi(endpoints.circles);
  const [multiplier, setMultiplier] = useState(machine.rate_multiplier);
  const [rentable, setRentable] = useState(machine.hourly_rate != null);
  const [hourly, setHourly] = useState(String(machine.hourly_rate ?? 60));
  const [visibility, setVisibility] = useState(machine.visibility);
  const [circleId, setCircleId] = useState(machine.circle_id ?? '');
  const [accepted, setAccepted] = useState<string[] | null>(machine.accepted_workloads);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setMultiplier(machine.rate_multiplier);
    setRentable(machine.hourly_rate != null);
    setHourly(String(machine.hourly_rate ?? 60));
    setVisibility(machine.visibility);
    setCircleId(machine.circle_id ?? '');
    setAccepted(machine.accepted_workloads);
  }, [machine.id, machine.rate_multiplier, machine.hourly_rate, machine.visibility, machine.circle_id, machine.accepted_workloads]);

  const runnable = useMemo(
    () => (workloads.data ?? []).filter((w) => w.requires.filter((r) => r !== 'python').every((r) => machine.capabilities.includes(r))),
    [workloads.data, machine.capabilities],
  );
  const examples = (workloads.data ?? []).filter((w) => ['video_transcode', 'blender_render', 'image_batch'].includes(w.workload_type));
  const isAccepted = (id: string) => accepted === null || accepted.includes(id);
  const toggle = (id: string) => {
    const base = accepted ?? runnable.map((w) => w.workload_type);
    setAccepted(base.includes(id) ? base.filter((x) => x !== id) : [...base, id]);
  };

  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      const hourlyRate = rentable ? Math.round(Number(hourly)) : null;
      if (rentable && (!hourlyRate || hourlyRate < 1)) throw new Error('Enter an hourly rate of at least 1 credit.');
      await endpoints.updateListing(machine.id, {
        rate_multiplier: multiplier,
        hourly_rate: hourlyRate,
        visibility,
        circle_id: visibility === 'circle' ? circleId || null : null,
        accepted_workloads: accepted,
      });
      toast.success('Listing saved.');
      bump();
      onSaved();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card>
      <CardHeader title="Marketplace listing" description="Set your price, whether people can rent the whole machine, who can use it and which services it accepts." />
      <div className="grid gap-6 p-5 lg:grid-cols-2">
        <div className="space-y-5">
          <Field label={`Price: ${rate(multiplier)} the market rate`} hint="Lower prices win more work in Economy jobs; higher prices still get Standard and Priority jobs.">
            <input type="range" min={0.25} max={5} step={0.05} value={multiplier} onChange={(e) => setMultiplier(Number(e.target.value))} className="w-full accent-accent" />
          </Field>
          {examples.length > 0 && (
            <div className="rounded-md border border-line bg-bg p-3 text-xs">
              <p className="mb-2 text-muted">You would earn, per verified unit:</p>
              <ul className="space-y-1">
                {examples.map((w) => (
                  <li key={w.workload_type} className="flex justify-between gap-3">
                    <span className="text-muted">{w.title}</span>
                    <span className="tabular-nums text-fg">{money(Math.max(1, Math.ceil(w.unit_price * multiplier)))} credits / {w.unit}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}

          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <span className="text-sm text-fg">Allow hourly rentals</span>
              <Toggle checked={rentable} onChange={setRentable} label="Allow hourly rentals" />
            </div>
            <p className="text-xs text-muted">A renter gets the whole machine for the hours they book; it runs only their jobs. You are paid for the time used.</p>
            {rentable && (
              <Field label="Credits per hour" htmlFor="hourly">
                <input id="hourly" className="input tabular-nums" inputMode="numeric" value={hourly} onChange={(e) => setHourly(e.target.value.replace(/[^0-9]/g, ''))} />
              </Field>
            )}
            {rentable && Number(hourly) > 0 && <p className="text-xs text-muted">8 hours overnight = {credits(Number(hourly) * 8)} credits.</p>}
          </div>
        </div>

        <div className="space-y-5">
          <div>
            <p className="label">Who can use it</p>
            <div className="grid grid-cols-2 gap-2">
              {(['public', 'circle'] as const).map((v) => (
                <button
                  key={v}
                  type="button"
                  onClick={() => setVisibility(v)}
                  className={cn('rounded-md border px-3 py-2 text-left text-sm', visibility === v ? 'border-accent bg-accent/5 text-fg' : 'border-line text-muted hover:text-fg')}
                >
                  {v === 'public' ? 'Everyone' : 'One circle only'}
                  <span className="block text-xs text-muted">{v === 'public' ? 'Listed in the marketplace' : 'Friends, family, a team'}</span>
                </button>
              ))}
            </div>
            {visibility === 'circle' && (
              (circles.data?.length ?? 0) === 0 ? (
                <p className="mt-2 text-xs text-muted">You are not in any circle yet. <Link to="/circles" className="text-accent hover:underline">Create or join one</Link>.</p>
              ) : (
                <select className="input mt-2" value={circleId} onChange={(e) => setCircleId(e.target.value)} aria-label="Circle">
                  <option value="">Choose a circle…</option>
                  {circles.data!.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
                </select>
              )
            )}
          </div>

          <div>
            <p className="label">Services this machine accepts</p>
            {runnable.length === 0 ? (
              <p className="text-xs text-muted">Connect the worker to detect what this machine can run.</p>
            ) : (
              <div className="space-y-1.5">
                {runnable.map((w) => (
                  <label key={w.workload_type} className="flex items-center gap-2 text-sm">
                    <input type="checkbox" className="h-4 w-4 accent-accent" checked={isAccepted(w.workload_type)} onChange={() => toggle(w.workload_type)} />
                    <span className="text-fg">{w.title}</span>
                  </label>
                ))}
              </div>
            )}
            {accepted !== null && (
              <button type="button" className="mt-2 text-xs text-accent hover:underline" onClick={() => setAccepted(null)}>Accept everything it can run</button>
            )}
          </div>
        </div>
      </div>
      <div className="flex items-center justify-end gap-3 border-t border-line px-5 py-3">
        {error && <Alert tone="error" className="mr-auto py-1.5">{error}</Alert>}
        <Button onClick={save} loading={busy}>Save listing</Button>
      </div>
    </Card>
  );
}
