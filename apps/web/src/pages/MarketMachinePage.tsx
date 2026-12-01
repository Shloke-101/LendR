import { Link, useParams } from 'react-router-dom';
import { ArrowLeft } from 'lucide-react';
import { Alert, Badge, Card, CardHeader, ErrorState, LoadingBlock } from '@/components/ui';
import { BorrowLocked, ResourceBar, SubmitJobForm } from '@/components/domain';
import { useApi } from '@/hooks/useApi';
import { endpoints } from '@/lib/api';
import { ago, bytes, date } from '@/lib/format';

export function MarketMachinePage() {
  const { id = '' } = useParams();
  const machine = useApi(() => endpoints.marketMachine(id), [id]);
  const summary = useApi(endpoints.credits);
  const workloads = useApi(endpoints.workloads);
  const m = machine.data;

  if (machine.loading) return <LoadingBlock />;
  if (machine.error || !m) return <Card><ErrorState message={machine.error ?? 'Machine not found.'} onRetry={machine.reload} /></Card>;

  const usedRam = m.total_ram ? 100 - (m.available_ram / m.total_ram) * 100 : 0;

  return (
    <div className="space-y-6">
      <Link to="/marketplace" className="inline-flex items-center gap-1.5 text-sm text-muted hover:text-fg"><ArrowLeft className="h-4 w-4" /> Compute Marketplace</Link>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-mono text-xl font-semibold">{m.public_id}</h1>
          <p className="mt-1 text-sm text-muted">{m.operating_system} · on LendR since {date(m.member_since)} · {m.tasks_completed} verified tasks completed</p>
        </div>
        {m.listed ? (
          <Badge tone={m.available_now ? 'success' : 'warning'} dot>{m.available_now ? 'Online · idle' : 'Online · busy'}</Badge>
        ) : (
          <Badge dot>{m.status === 'paused' ? 'Not sharing' : 'Offline'}</Badge>
        )}
      </div>

      {!m.listed && <Alert tone="warning">This machine is no longer available. It went offline or its owner stopped sharing. Last seen {ago(m.last_heartbeat)}.</Alert>}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-[1fr_1.4fr]">
        <Card>
          <CardHeader title="Resources" description={m.listed ? `Updated ${ago(m.last_heartbeat)}` : 'Last reported'} />
          <div className="space-y-4 p-5">
            <ResourceBar label="CPU in use" used={m.listed ? m.cpu_usage : 0} detail={m.listed ? `${m.cpu_usage.toFixed(0)}%` : '—'} />
            <ResourceBar label="RAM in use" used={m.listed ? usedRam : 0} detail={m.listed ? `${bytes(m.available_ram)} free` : '—'} />
            <dl className="space-y-2 pt-1 text-sm">
              {[
                ['CPU', m.cpu_model],
                ['Threads available', `${m.available_cores} of ${m.cpu_cores}`],
                ['RAM capacity', bytes(m.total_ram)],
                ['GPU', m.gpu_available ? `${m.gpu_info} (listed for discovery; tasks run on CPU)` : 'None'],
                ['Price', `${m.credits_per_task} credits per task`],
              ].map(([k, v]) => (
                <div key={k} className="flex justify-between gap-4 border-b border-line/60 pb-2">
                  <dt className="text-muted">{k}</dt>
                  <dd className="text-right">{v}</dd>
                </div>
              ))}
            </dl>
          </div>
        </Card>

        <Card>
          <CardHeader title="Borrow this machine" description="Run a verified job on this machine. Credits are reserved now and paid only when the result checks out." />
          {m.is_own ? (
            <div className="p-5"><Alert tone="info">This is your own machine. You can’t borrow from yourself.</Alert></div>
          ) : summary.loading || workloads.loading ? (
            <LoadingBlock />
          ) : summary.error || workloads.error ? (
            <ErrorState message={summary.error ?? workloads.error ?? ''} onRetry={() => { summary.reload(); workloads.reload(); }} />
          ) : !summary.data?.borrow_unlocked ? (
            <BorrowLocked summary={summary.data} />
          ) : !m.listed ? (
            <div className="p-5 text-sm text-muted">Borrowing is unavailable while this machine is offline. <Link to="/marketplace" className="text-accent hover:underline">Find another machine</Link>.</div>
          ) : (
            <div className="p-5">
              <SubmitJobForm workloads={workloads.data ?? []} summary={summary.data} targetMachineId={m.id} targetLabel={m.public_id} />
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}
