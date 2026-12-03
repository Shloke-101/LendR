import { Link } from 'react-router-dom';
import { Bar, BarChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { Activity, ArrowRight, Box, Cpu, Film, FlaskConical, Image as ImageIcon, Plus } from 'lucide-react';
import { Button, Card, CardHeader, EmptyState, ErrorState, LoadingBlock, Stat } from '@/components/ui';
import { ContributionJourney, MachineBadges } from '@/components/domain';
import { useApi } from '@/hooks/useApi';
import { endpoints } from '@/lib/api';
import { tokenColor } from '@/lib/utils';
import { ago, bytes, credits, duration } from '@/lib/format';

const QUICK = [
  { to: '/jobs/new/video_transcode', icon: Film, title: 'Encode a video', text: 'H.264 / H.265 in minutes' },
  { to: '/jobs/new/blender_render', icon: Box, title: 'Render in Blender', text: 'Frames on many GPUs' },
  { to: '/jobs/new/image_batch', icon: ImageIcon, title: 'Process photos', text: 'Resize and convert in bulk' },
  { to: '/jobs/new/ml_sweep', icon: FlaskConical, title: 'Train models', text: 'Sweeps and distributed runs' },
];

export function OverviewPage() {
  const summary = useApi(endpoints.credits);
  const machines = useApi(endpoints.machines);
  const network = useApi(endpoints.network);
  const daily = useApi(() => endpoints.daily(14));

  const s = summary.data;
  const hasEarnings = (daily.data ?? []).some((d) => d.earned > 0 || d.spent > 0);

  return (
    <div className="space-y-6">
      {/* Quick start: the most used services */}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {QUICK.map(({ to, icon: Icon, title, text }) => (
          <Link key={to} to={to} className="group flex items-start gap-3 rounded-lg border border-line bg-card p-4 transition-colors hover:border-accent/50">
            <span className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-md border border-accent/25 bg-accent/10 text-accent"><Icon className="h-4 w-4" /></span>
            <span className="min-w-0">
              <span className="block text-sm font-medium text-fg">{title}</span>
              <span className="block truncate text-xs text-muted">{text}</span>
            </span>
          </Link>
        ))}
      </div>

      {/* A. Credit balance */}
      <Card>
        <CardHeader title="Credit balance" action={<Link to="/credits" className="text-xs text-accent hover:underline">View history</Link>} />
        {summary.loading ? (
          <LoadingBlock />
        ) : summary.error || !s ? (
          <ErrorState message={summary.error ?? 'Unable to load credits.'} onRetry={summary.reload} />
        ) : (
          <div className="grid grid-cols-1 gap-6 p-5 lg:grid-cols-[1fr_1.1fr]">
            <div className="grid grid-cols-2 gap-5 sm:grid-cols-4 lg:grid-cols-2">
              <Stat label="Available" value={credits(s.available)} hint={s.reserved ? `${credits(s.reserved)} reserved for jobs` : 'Ready to spend'} />
              <Stat label="Total earned" value={credits(s.lifetime_earned)} hint="Lifetime" />
              <Stat label="Total spent" value={credits(s.lifetime_spent)} hint="Lifetime" />
              <Stat label="Reserved" value={credits(s.reserved)} hint="Held for running jobs" />
            </div>
            <div className="rounded-md border border-line bg-bg p-4">
              <ContributionJourney summary={s} />
              {!s.borrow_unlocked && (
                <Link to="/machines" className="mt-4 inline-block">
                  <Button size="sm" variant="secondary">Share a machine <ArrowRight className="h-3.5 w-3.5" /></Button>
                </Link>
              )}
              {s.borrow_unlocked && (
                <Link to="/marketplace" className="mt-4 inline-block">
                  <Button size="sm">Browse the marketplace <ArrowRight className="h-3.5 w-3.5" /></Button>
                </Link>
              )}
            </div>
          </div>
        )}
      </Card>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        {/* B. My computers */}
        <Card>
          <CardHeader title="My computers" action={<Link to="/machines" className="text-xs text-accent hover:underline">Manage</Link>} />
          {machines.loading ? (
            <LoadingBlock />
          ) : machines.error ? (
            <ErrorState message={machines.error} onRetry={machines.reload} />
          ) : !machines.data?.length ? (
            <EmptyState
              icon={Cpu}
              title="No machines yet"
              description="Register a computer and run the LendR worker on it to start earning credits."
              action={<Link to="/machines?add=1"><Button size="sm"><Plus className="h-3.5 w-3.5" /> Add machine</Button></Link>}
            />
          ) : (
            <ul className="divide-y divide-line">
              {machines.data.map((m) => (
                <li key={m.id}>
                  <Link to={`/machines/${m.id}`} className="flex flex-col gap-2 px-5 py-3.5 hover:bg-panel/50 sm:flex-row sm:items-center sm:justify-between sm:gap-3">
                    <div className="min-w-0">
                      <p className="truncate text-sm font-medium">{m.name}</p>
                      <p className="truncate text-xs text-muted">
                        {m.ever_connected
                          ? `${m.cpu_model} · ${m.cpu_cores} threads · ${bytes(m.available_ram)} free of ${bytes(m.total_ram)}`
                          : 'Run the worker to connect this machine'}
                      </p>
                      {m.connected && (
                        <p className="mt-0.5 text-xs text-muted">
                          CPU {m.cpu_usage.toFixed(0)}% · {m.is_sharing ? `contributing ${m.cpu_cores} threads` : 'not contributing'} · {credits(m.credits_earned)} credits earned
                        </p>
                      )}
                    </div>
                    <MachineBadges machine={m} />
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </Card>

        {/* C. Network activity */}
        <Card>
          <CardHeader title="Network activity" description="Live totals across all LendR members" />
          {network.loading ? (
            <LoadingBlock />
          ) : network.error || !network.data ? (
            <ErrorState message={network.error ?? 'Unable to load network activity.'} onRetry={network.reload} />
          ) : (
            <div className="grid grid-cols-2 gap-5 p-5">
              <Stat label="Connected machines" value={network.data.connected_machines} hint={`${network.data.sharing_machines} sharing`} />
              <Stat label="Available resources" value={`${network.data.available_cores} threads`} hint={`${bytes(network.data.available_ram)} RAM free`} />
              <Stat label="Active sessions" value={network.data.active_tasks} hint={`${network.data.active_jobs} jobs in progress`} />
              <Stat label="Completed jobs" value={network.data.completed_jobs_24h} hint="Last 24 hours" />
            </div>
          )}
        </Card>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-[1.4fr_1fr]">
        <Card>
          <CardHeader title="Recent completed jobs" description="Anonymised. Includes network contribution tasks." />
          {network.loading ? (
            <LoadingBlock />
          ) : !network.data?.recent_completed.length ? (
            <EmptyState icon={Activity} title="No completed jobs yet" description="Jobs appear here as soon as a machine on the network finishes one." />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full">
                <thead className="border-b border-line">
                  <tr><th className="th">Job</th><th className="th">Machine</th><th className="th">Duration</th><th className="th">Finished</th></tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {network.data.recent_completed.map((j) => (
                    <tr key={j.id}>
                      <td className="td">
                        <p>{j.workload_title}</p>
                        <p className="text-xs text-muted">{j.kind === 'borrow' ? `Borrowed · ${j.tasks} tasks` : 'Network contribution task'}</p>
                      </td>
                      <td className="td font-mono text-xs text-muted">{j.machines.join(', ') || '—'}</td>
                      <td className="td tabular-nums text-muted">{duration(j.duration_seconds)}</td>
                      <td className="td text-muted">{ago(j.completed_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>

        <Card>
          <CardHeader title="Your credits, last 14 days" />
          {daily.loading ? (
            <LoadingBlock />
          ) : !hasEarnings ? (
            <EmptyState title="No credit activity yet" description="Earned and spent credits will be charted here." />
          ) : (
            <div className="h-56 px-2 py-4">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={daily.data ?? []} margin={{ top: 4, right: 12, left: -12, bottom: 0 }}>
                  <XAxis dataKey="date" tickFormatter={(d: string) => d.slice(5)} tick={{ fill: tokenColor('muted'), fontSize: 11 }} axisLine={{ stroke: tokenColor('line') }} tickLine={false} />
                  <YAxis tick={{ fill: tokenColor('muted'), fontSize: 11 }} axisLine={false} tickLine={false} allowDecimals={false} />
                  <Tooltip
                    cursor={{ fill: tokenColor('muted', 0.08) }}
                    contentStyle={{ background: tokenColor('panel'), border: `1px solid ${tokenColor('line')}`, borderRadius: 6, fontSize: 12 }}
                    labelStyle={{ color: tokenColor('fg') }}
                  />
                  <Bar dataKey="earned" name="Earned" fill={tokenColor('accent')} radius={[3, 3, 0, 0]} />
                  <Bar dataKey="spent" name="Spent" fill={tokenColor('muted', 0.55)} radius={[3, 3, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}
