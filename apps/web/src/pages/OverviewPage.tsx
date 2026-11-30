import {
  CheckCircle2,
  Coins,
  Cpu,
  Database,
  HardDrive,
  Layers,
  Server,
  Unlock,
  Lock,
  XCircle,
} from 'lucide-react';
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { Badge } from '@/components/ui/badge';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { useAppStore } from '@/store/useAppStore';

export function OverviewPage() {
  const { health, dashboard, wsConnected } = useAppStore();

  const postgresOk = health?.dependencies?.postgres?.status === 'ok';
  const redisOk = health?.dependencies?.redis?.status === 'ok';
  const apiOk = Boolean(health);

  const lifetimeEarned = dashboard?.lifetime_earned ?? 0;
  const threshold = dashboard?.borrow_unlock_threshold ?? 1000;
  const progressPct = Math.min(100, Math.round((lifetimeEarned / threshold) * 100));

  const kpis = [
    {
      label: 'Spendable LP Balance',
      value: `${(dashboard?.spendable_balance ?? 0).toLocaleString()} LP`,
      sub: `Reserved: ${dashboard?.reserved_balance ?? 0} LP`,
      icon: Coins,
    },
    {
      label: 'Lifetime LP Earned',
      value: `${lifetimeEarned.toLocaleString()} LP`,
      sub: `Demo rate: ${dashboard?.demo_reward_rate_per_task ?? 10} LP / task`,
      icon: Layers,
    },
    {
      label: 'Connected Devices',
      value: `${dashboard?.connected_devices ?? 0} / ${dashboard?.total_devices ?? 0}`,
      sub: `${dashboard?.total_compute_tasks ?? 0} verified tasks executed`,
      icon: Cpu,
    },
    {
      label: 'Jobs (Active / Done)',
      value: `${dashboard?.active_jobs ?? 0} / ${dashboard?.completed_jobs ?? 0}`,
      sub: wsConnected ? 'Live WS telemetry active' : 'Polling API telemetry',
      icon: Server,
    },
  ];

  const series = dashboard?.activity_series ?? [];

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-white">
            Network Overview
          </h1>
          <p className="text-sm text-slate-400">
            Real-time coordinator telemetry, worker capacity, and LendR Points ledger.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Badge tone={dashboard?.borrow_unlocked ? 'success' : 'accent'}>
            {dashboard?.borrow_unlocked ? (
              <>
                <Unlock className="h-3 w-3" /> Peer Borrowing Unlocked
              </>
            ) : (
              <>
                <Lock className="h-3 w-3" /> Borrow Unlock: {lifetimeEarned}/{threshold} LP
              </>
            )}
          </Badge>
        </div>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {kpis.map((item) => {
          const Icon = item.icon;
          return (
            <Card key={item.label}>
              <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
                <CardDescription className="text-xs font-medium text-slate-400">
                  {item.label}
                </CardDescription>
                <Icon className="h-4 w-4 text-blue-400" />
              </CardHeader>
              <CardContent>
                <p className="font-mono text-2xl font-semibold tabular-nums text-white">
                  {item.value}
                </p>
                <p className="mt-1 text-xs text-slate-500">{item.sub}</p>
              </CardContent>
            </Card>
          );
        })}
      </div>

      <Card>
        <CardHeader className="flex flex-row items-center justify-between space-y-0">
          <div>
            <CardTitle>Borrowing Unlock Progress</CardTitle>
            <CardDescription>
              Reach 1,000 lifetime LP via verified compute tasks to unlock peer borrowing
              (eligibility uses lifetime LP, not current spendable balance).
            </CardDescription>
          </div>
          <span className="font-mono text-sm font-semibold tabular-nums text-blue-300">
            {progressPct}%
          </span>
        </CardHeader>
        <CardContent>
          <div className="h-2.5 w-full overflow-hidden rounded-full bg-slate-800/90">
            <div
              className="h-full rounded-full bg-gradient-to-r from-blue-500 to-violet-500 transition-all duration-500"
              style={{ width: `${progressPct}%` }}
            />
          </div>
        </CardContent>
      </Card>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Recent LP Earnings</CardTitle>
            <CardDescription>
              Verified task rewards recorded in PostgreSQL (demonstration reward rate:{' '}
              {dashboard?.demo_reward_rate_per_task ?? 10} LP/task).
            </CardDescription>
          </CardHeader>
          <CardContent className="h-64">
            {series.length > 0 ? (
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={series}>
                  <defs>
                    <linearGradient id="lpGrad" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#3b82f6" stopOpacity={0.45} />
                      <stop offset="95%" stopColor="#3b82f6" stopOpacity={0.02} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.12)" />
                  <XAxis dataKey="label" stroke="#64748b" fontSize={11} />
                  <YAxis stroke="#64748b" fontSize={11} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: '#0c1324',
                      borderColor: 'rgba(148,163,184,0.2)',
                      borderRadius: '12px',
                      fontSize: '12px',
                    }}
                  />
                  <Area
                    type="monotone"
                    dataKey="lp_earned"
                    stroke="#3b82f6"
                    strokeWidth={2}
                    fill="url(#lpGrad)"
                    name="LP Earned"
                  />
                </AreaChart>
              </ResponsiveContainer>
            ) : (
              <div className="flex h-full items-center justify-center rounded-xl border border-dashed border-slate-800 text-xs text-slate-500">
                No verified earnings yet. Connect a worker node and complete a job to populate
                this chart.
              </div>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Compute Contribution (Tasks Verified)</CardTitle>
            <CardDescription>
              Actual completed worker chunks grouped by execution window.
            </CardDescription>
          </CardHeader>
          <CardContent className="h-64">
            {series.length > 0 ? (
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={series}>
                  <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.12)" />
                  <XAxis dataKey="label" stroke="#64748b" fontSize={11} />
                  <YAxis stroke="#64748b" fontSize={11} allowDecimals={false} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: '#0c1324',
                      borderColor: 'rgba(148,163,184,0.2)',
                      borderRadius: '12px',
                      fontSize: '12px',
                    }}
                  />
                  <Bar
                    dataKey="tasks_completed"
                    fill="#8b5cf6"
                    radius={[6, 6, 0, 0]}
                    name="Tasks Completed"
                  />
                </BarChart>
              </ResponsiveContainer>
            ) : (
              <div className="flex h-full items-center justify-center rounded-xl border border-dashed border-slate-800 text-xs text-slate-500">
                No compute tasks recorded yet.
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle>Recent Ledger &amp; Network Activity</CardTitle>
            <CardDescription>Latest verified LP ledger events.</CardDescription>
          </CardHeader>
          <CardContent>
            {dashboard?.recent_activity && dashboard.recent_activity.length > 0 ? (
              <div className="space-y-2">
                {dashboard.recent_activity.map((ev) => (
                  <div
                    key={ev.id}
                    className="flex items-center justify-between rounded-xl border border-slate-800/80 bg-slate-900/40 px-4 py-2.5 text-xs"
                  >
                    <div>
                      <p className="font-medium text-slate-200">{ev.description}</p>
                      <p className="text-slate-500">
                        {new Date(ev.created_at).toLocaleString()}
                      </p>
                    </div>
                    <Badge tone={ev.type === 'reward' ? 'success' : 'accent'}>
                      {ev.type === 'reward' ? `+${ev.amount}` : ev.amount} LP ({ev.type})
                    </Badge>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-xs text-slate-500">No ledger activity recorded yet.</p>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Infrastructure Status</CardTitle>
            <CardDescription>Coordinator dependency health.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-2.5 text-xs">
            {[
              { name: 'FastAPI API', ok: apiOk, icon: Server },
              { name: 'PostgreSQL', ok: postgresOk, icon: Database },
              { name: 'Redis Queue', ok: redisOk, icon: HardDrive },
            ].map((dep) => {
              const Icon = dep.icon;
              return (
                <div
                  key={dep.name}
                  className="flex items-center justify-between rounded-xl border border-slate-800/80 bg-slate-900/50 px-3 py-2"
                >
                  <div className="flex items-center gap-2 text-slate-300">
                    <Icon className="h-3.5 w-3.5 text-blue-400" />
                    <span>{dep.name}</span>
                  </div>
                  {dep.ok ? (
                    <span className="inline-flex items-center gap-1 text-emerald-400">
                      <CheckCircle2 className="h-3.5 w-3.5" /> OK
                    </span>
                  ) : (
                    <span className="inline-flex items-center gap-1 text-rose-400">
                      <XCircle className="h-3.5 w-3.5" /> Offline
                    </span>
                  )}
                </div>
              );
            })}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
