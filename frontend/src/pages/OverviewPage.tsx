import { Link } from 'react-router-dom';
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { ArrowUpRight, Box, Film, FlaskConical, Image as ImageIcon, Mic, Plus } from 'lucide-react';
import { Button, Card, CardHeader, EmptyState, ErrorState, LoadingBlock, Stat } from '@/components/ui';
import { ContributionJourney, MachineBadges } from '@/components/domain';
import { useApi } from '@/hooks/useApi';
import { endpoints } from '@/lib/api';
import { useSession } from '@/lib/store';
import { tokenColor } from '@/lib/utils';
import { ago, bytes, credits, duration } from '@/lib/format';

const QUICK = [
  { to: '/jobs/new/video_transcode', title: 'Encode a video', icon: Film },
  { to: '/jobs/new/blender_render', title: 'Render in Blender', icon: Box },
  { to: '/jobs/new/image_batch', title: 'Edit photos', icon: ImageIcon },
  { to: '/jobs/new/audio_transcribe', title: 'Transcribe audio', icon: Mic },
  { to: '/jobs/new/ml_sweep', title: 'Train a model', icon: FlaskConical },
];

function greeting(): string {
  const h = new Date().getHours();
  return h < 12 ? 'Good morning' : h < 18 ? 'Good afternoon' : 'Good evening';
}

const headerLink = 'inline-flex items-center gap-1 text-muted transition-colors duration-fast hover:text-fg';

export function OverviewPage() {
  const profile = useSession((s) => s.profile);
  const summary = useApi(endpoints.credits);
  const machines = useApi(endpoints.machines);
  const network = useApi(endpoints.network);
  const daily = useApi(() => endpoints.daily(14));

  const s = summary.data;
  const hasEarnings = (daily.data ?? []).some((d) => d.earned > 0 || d.spent > 0);
  const firstName = profile?.full_name.split(' ')[0];
  const today = new Date().toLocaleDateString(undefined, { weekday: 'long', month: 'long', day: 'numeric' });

  return (
    <div className="space-y-8">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="eyebrow mb-2">{today}</p>
          <h1 className="text-2xl font-semibold tracking-tight">
            {greeting()}
            {firstName ? `, ${firstName}` : ''}
          </h1>
          <p className="mt-1.5 text-sm text-muted">Here’s what’s happening across your machines and the network.</p>
        </div>
        <div className="flex gap-2">
          <Link to="/machines?add=1"><Button variant="secondary"><Plus className="h-4 w-4" /> Add machine</Button></Link>
          <Link to="/jobs/new"><Button>New job</Button></Link>
        </div>
      </div>

      <div className="stagger grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-5">
        {QUICK.map(({ to, title, icon: Icon }) => (
          <Link
            key={to}
            to={to}
            className="group flex items-center gap-3 rounded-lg border border-line bg-panel px-3 py-2.5 text-sm transition-[border-color,background-color,transform] duration-base ease-out hover:-translate-y-px hover:border-line-strong hover:bg-card"
          >
            <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-md border border-line bg-bg text-muted transition-colors duration-fast group-hover:text-fg">
              <Icon className="h-3.5 w-3.5" />
            </span>
            <span className="truncate text-muted transition-colors duration-fast group-hover:text-fg">{title}</span>
          </Link>
        ))}
      </div>

      {/* A. Credit balance */}
      <Card>
        <CardHeader title="Credits" action={<Link to="/credits" className={headerLink}>View history <ArrowUpRight className="h-3 w-3" /></Link>} />
        {summary.loading ? (
          <LoadingBlock />
        ) : summary.error || !s ? (
          <ErrorState message={summary.error ?? 'Unable to load credits.'} onRetry={summary.reload} />
        ) : (
          <div className="grid grid-cols-1 lg:grid-cols-[1.3fr_1fr]">
            <div className="grid grid-cols-2 divide-line sm:grid-cols-4 sm:divide-x lg:border-r lg:border-line">
              <Stat className="p-5" label="Available" value={credits(s.available)} />
              <Stat className="p-5" label="Earned" value={credits(s.lifetime_earned)} />
              <Stat className="p-5" label="Spent" value={credits(s.lifetime_spent)} />
              <Stat className="p-5" label="On hold" value={credits(s.reserved)} />
            </div>
            <div className="border-t border-line p-5 lg:border-t-0">
              <ContributionJourney summary={s} compact />
              <Link to={s.borrow_unlocked ? '/marketplace' : '/machines'} className="mt-4 inline-block">
                <Button size="sm" variant="secondary">{s.borrow_unlocked ? 'Go to marketplace' : 'Share a machine'}</Button>
              </Link>
            </div>
          </div>
        )}
      </Card>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        {/* B. My machines */}
        <Card>
          <CardHeader title="My machines" action={<Link to="/machines" className={headerLink}>Manage <ArrowUpRight className="h-3 w-3" /></Link>} />
          {machines.loading ? (
            <LoadingBlock />
          ) : machines.error ? (
            <ErrorState message={machines.error} onRetry={machines.reload} />
          ) : !machines.data?.length ? (
            <EmptyState
              title="No machines yet."
              description="Connect a computer to start earning credits while it sits idle."
              action={<Link to="/machines?add=1"><Button size="sm"><Plus className="h-3.5 w-3.5" /> Add machine</Button></Link>}
            />
          ) : (
            <ul className="stagger divide-y divide-line">
              {machines.data.map((m) => (
                <li key={m.id}>
                  <Link to={`/machines/${m.id}`} className="flex flex-col gap-2 px-5 py-3.5 transition-colors duration-fast hover:bg-card sm:flex-row sm:items-center sm:justify-between sm:gap-3">
                    <div className="min-w-0">
                      <p className="truncate text-sm font-medium">{m.name}</p>
                      <p className="truncate text-xs text-muted">
                        {m.ever_connected
                          ? `${m.cpu_model} · ${m.cpu_cores} threads · ${bytes(m.available_ram)} free of ${bytes(m.total_ram)}`
                          : 'Run the worker to connect this machine'}
                      </p>
                      {m.connected && (
                        <p className="mt-0.5 text-xs text-subtle">
                          CPU {m.cpu_usage.toFixed(0)}% · {m.is_sharing ? 'sharing' : 'not sharing'} · {credits(m.credits_earned)} earned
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
          <CardHeader title="Network" description="Live across all of LendR" />
          {network.loading ? (
            <LoadingBlock />
          ) : network.error || !network.data ? (
            <ErrorState message={network.error ?? 'Unable to load network activity.'} onRetry={network.reload} />
          ) : (
            <div className="grid grid-cols-2">
              <Stat className="border-b border-r border-line p-5" label="Machines online" value={network.data.connected_machines} hint={`${network.data.sharing_machines} sharing`} />
              <Stat className="border-b border-line p-5" label="Free CPU threads" value={network.data.available_cores} hint={`${bytes(network.data.available_ram)} RAM free`} />
              <Stat className="border-r border-line p-5" label="Jobs running" value={network.data.active_jobs} />
              <Stat className="p-5" label="Jobs done today" value={network.data.completed_jobs_24h} />
            </div>
          )}
        </Card>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-[1.4fr_1fr]">
        <Card>
          <CardHeader title="Recently finished" />
          {network.loading ? (
            <LoadingBlock />
          ) : !network.data?.recent_completed.length ? (
            <EmptyState title="Nothing yet." description="Completed jobs from across the network will appear here." />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full">
                <thead className="border-b border-line">
                  <tr><th className="th">Job</th><th className="th">Machine</th><th className="th">Duration</th><th className="th">Finished</th></tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {network.data.recent_completed.map((j) => (
                    <tr key={j.id} className="transition-colors duration-fast hover:bg-card">
                      <td className="td">
                        <p>{j.workload_title}</p>
                        <p className="text-xs text-subtle">{j.kind === 'borrow' ? `${j.tasks} tasks` : 'starter task'}</p>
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
          <CardHeader
            title="Last 14 days"
            action={
              hasEarnings ? (
                <span className="flex items-center gap-3 text-subtle">
                  <span className="flex items-center gap-1.5"><span className="h-2 w-2 rounded-sm bg-fg" />Earned</span>
                  <span className="flex items-center gap-1.5"><span className="h-2 w-2 rounded-sm bg-subtle" />Spent</span>
                </span>
              ) : undefined
            }
          />
          {daily.loading ? (
            <LoadingBlock />
          ) : !hasEarnings ? (
            <EmptyState title="Nothing yet." description="Daily credits earned and spent will chart here." />
          ) : (
            <div className="h-56 px-2 py-4">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={daily.data ?? []} margin={{ top: 4, right: 12, left: -12, bottom: 0 }} barGap={2}>
                  <CartesianGrid vertical={false} stroke={tokenColor('line')} strokeDasharray="2 4" />
                  <XAxis dataKey="date" tickFormatter={(d: string) => d.slice(5)} tick={{ fill: tokenColor('subtle'), fontSize: 11 }} axisLine={{ stroke: tokenColor('line') }} tickLine={false} />
                  <YAxis tick={{ fill: tokenColor('subtle'), fontSize: 11 }} axisLine={false} tickLine={false} allowDecimals={false} />
                  <Tooltip
                    cursor={{ fill: tokenColor('fg', 0.04) }}
                    contentStyle={{ background: tokenColor('panel'), border: `1px solid ${tokenColor('line')}`, borderRadius: 8, fontSize: 12 }}
                    labelStyle={{ color: tokenColor('fg') }}
                  />
                  <Bar dataKey="earned" name="Earned" fill={tokenColor('fg')} radius={[3, 3, 0, 0]} animationDuration={700} animationEasing="ease-out" />
                  <Bar dataKey="spent" name="Spent" fill={tokenColor('subtle')} radius={[3, 3, 0, 0]} animationDuration={700} animationEasing="ease-out" />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}
