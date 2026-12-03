import { useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ArrowLeft, ArrowRight, Clock } from 'lucide-react';
import { Alert, Badge, Button, Card, CardHeader, ErrorState, LoadingBlock } from '@/components/ui';
import { ResourceBar } from '@/components/domain';
import { CapabilityChips, PriceTag, RentDialog, Reputation, ServiceIcon } from '@/components/market';
import { useApi } from '@/hooks/useApi';
import { endpoints } from '@/lib/api';
import { ago, bytes, credits, date, money } from '@/lib/format';

export function MarketMachinePage() {
  const { id = '' } = useParams();
  const machine = useApi(() => endpoints.marketMachine(id), [id]);
  const workloads = useApi(endpoints.workloads);
  const [renting, setRenting] = useState(false);
  const m = machine.data;

  if (machine.loading) return <LoadingBlock />;
  if (machine.error || !m) return <Card><ErrorState message={machine.error ?? 'Machine not found.'} onRetry={machine.reload} /></Card>;

  const usedRam = m.total_ram ? 100 - (m.available_ram / m.total_ram) * 100 : 0;
  const services = (workloads.data ?? []).filter(
    (w) =>
      w.requires.filter((r) => r !== 'python').every((r) => m.capabilities.includes(r)) &&
      (m.accepted_workloads === null || m.accepted_workloads.includes(w.workload_type)),
  );

  return (
    <div className="space-y-6">
      <Link to="/marketplace?view=machines" className="inline-flex items-center gap-1.5 text-sm text-muted hover:text-fg"><ArrowLeft className="h-4 w-4" /> Machines</Link>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-mono text-xl font-semibold">{m.public_id}</h1>
          <p className="mt-1 text-sm text-muted">{m.operating_system} · on LendR since {date(m.member_since)}{m.circle_name ? ` · shared with ${m.circle_name}` : ''}</p>
          <div className="mt-2 flex flex-wrap items-center gap-3"><Reputation score={m.reputation} verified={m.verified_tasks} /><PriceTag multiplier={m.rate_multiplier} /></div>
        </div>
        <div className="flex items-center gap-2">
          {m.listed ? (
            <Badge tone={m.rented_by_you ? 'accent' : m.available_now ? 'success' : 'warning'} dot>{m.rented_by_you ? 'Rented by you' : m.available_now ? 'Online · idle' : 'Online · busy'}</Badge>
          ) : (
            <Badge dot>{m.status === 'paused' ? 'Not sharing' : 'Offline'}</Badge>
          )}
          {m.rentable && !m.is_own && <Button onClick={() => setRenting(true)}><Clock className="h-4 w-4" />Rent · {credits(m.hourly_rate ?? 0)}/h</Button>}
        </div>
      </div>

      {!m.listed && <Alert tone="warning">This machine is no longer available. It went offline or its owner stopped sharing. Last seen {ago(m.last_heartbeat)}.</Alert>}
      {m.is_own && <Alert tone="info">This is your own machine. You can’t borrow from yourself.</Alert>}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)]">
        <Card>
          <CardHeader title="Hardware" description={m.listed ? `Updated ${ago(m.last_heartbeat)}` : 'Last reported'} />
          <div className="space-y-4 p-5">
            <ResourceBar label="CPU in use" used={m.listed ? m.cpu_usage : 0} detail={m.listed ? `${m.cpu_usage.toFixed(0)}%` : '—'} />
            <ResourceBar label="RAM in use" used={m.listed ? usedRam : 0} detail={m.listed ? `${bytes(m.available_ram)} free` : '—'} />
            <dl className="space-y-2 pt-1 text-sm">
              {[
                ['CPU', m.cpu_model],
                ['Threads available', `${m.available_cores} of ${m.cpu_cores}`],
                ['RAM capacity', bytes(m.total_ram)],
                ['GPU', m.gpu_available ? m.gpu_info : 'None'],
                ['Verified tasks', m.tasks_completed.toLocaleString()],
              ].map(([k, v]) => (
                <div key={k} className="flex justify-between gap-4 border-b border-line/60 pb-2">
                  <dt className="text-muted">{k}</dt>
                  <dd className="truncate text-right">{v}</dd>
                </div>
              ))}
            </dl>
            <div>
              <p className="mb-1.5 text-sm text-muted">Can run</p>
              <CapabilityChips caps={m.capabilities} />
            </div>
          </div>
        </Card>

        <Card>
          <CardHeader title="Run a job on this machine" description="The job runs only here, at this machine's price. Credits are reserved now and paid only when the result checks out." />
          {workloads.loading ? (
            <LoadingBlock />
          ) : services.length === 0 ? (
            <div className="p-5 text-sm text-muted">This machine accepts only the built-in network tasks right now.</div>
          ) : (
            <ul className="divide-y divide-line">
              {services.map((w) => (
                <li key={w.workload_type}>
                  <Link
                    to={m.listed && !m.is_own ? `/jobs/new/${w.workload_type}?machine=${m.id}` : '#'}
                    className={`flex items-center gap-3 px-5 py-3 ${m.listed && !m.is_own ? 'hover:bg-panel/60' : 'pointer-events-none opacity-60'}`}
                  >
                    <ServiceIcon icon={w.icon} className="h-9 w-9" />
                    <div className="min-w-0 flex-1">
                      <p className="text-sm font-medium text-fg">{w.title}</p>
                      <p className="truncate text-xs text-muted">{w.tagline}</p>
                    </div>
                    <p className="text-right text-xs text-muted">
                      <span className="text-sm font-semibold tabular-nums text-fg">{money(Math.max(1, Math.ceil(w.unit_price * m.rate_multiplier)))}</span> / {w.unit}
                    </p>
                    <ArrowRight className="h-4 w-4 text-muted" />
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
      {renting && <RentDialog machine={m} open onClose={() => setRenting(false)} />}
    </div>
  );
}
