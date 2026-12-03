import { useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { ArrowLeft, KeyRound, ListChecks, Trash2 } from 'lucide-react';
import { Alert, Badge, Button, Card, CardHeader, ConfirmDialog, Dialog, EmptyState, ErrorState, LoadingBlock, Stat } from '@/components/ui';
import { ConnectInstructions, MachineBadges, ResourceBar } from '@/components/domain';
import { CapabilityChips, Reputation } from '@/components/market';
import { ListingCard } from '@/pages/ListingCard';
import { SharingToggle } from '@/pages/MachinesPage';
import { useApi } from '@/hooks/useApi';
import { endpoints, errorMessage } from '@/lib/api';
import { ago, bytes, credits, dateTime, WORKLOAD_LABEL } from '@/lib/format';
import { toast, useSession } from '@/lib/store';

export function MachineDetailPage() {
  const { id = '' } = useParams();
  const navigate = useNavigate();
  const bump = useSession((s) => s.bump);
  const { data: m, error, loading, reload } = useApi(() => endpoints.machine(id), [id]);
  const [confirm, setConfirm] = useState<'key' | 'remove' | null>(null);
  const [busy, setBusy] = useState(false);
  const [newKey, setNewKey] = useState<string | null>(null);

  if (loading) return <LoadingBlock />;
  if (error || !m) return <Card><ErrorState message={error ?? 'Machine not found.'} onRetry={reload} /></Card>;

  const rotate = async () => {
    setBusy(true);
    try {
      const res = await endpoints.rotateKey(m.id);
      setNewKey(res.connect_key);
      setConfirm(null);
      bump();
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const remove = async () => {
    setBusy(true);
    try {
      await endpoints.removeMachine(m.id);
      toast.success(`${m.name} removed.`);
      bump();
      navigate('/machines');
    } catch (err) {
      toast.error(errorMessage(err));
      setConfirm(null);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      <Link to="/machines" className="inline-flex items-center gap-1.5 text-sm text-muted hover:text-fg"><ArrowLeft className="h-4 w-4" /> My Machines</Link>

      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-xl font-semibold">{m.name}</h1>
          <p className="mt-1 text-sm text-muted">Marketplace ID <span className="font-mono text-fg">{m.public_id}</span> · added {dateTime(m.created_at)}</p>
        </div>
        <div className="flex items-center gap-3">
          <MachineBadges machine={m} />
          <SharingToggle machine={m} />
        </div>
      </div>

      {!m.ever_connected && <Alert tone="info">This machine has never connected. Run the LendR worker with its connect key. If you lost the key, generate a new one below.</Alert>}
      {m.ever_connected && !m.connected && <Alert tone="warning">Offline. Last heartbeat {ago(m.last_heartbeat)}. Start the worker on this machine to reconnect.</Alert>}
      {m.connected && !m.is_sharing && <Alert tone="info">Online but not sharing. Turn on sharing to list it in the marketplace and earn credits.</Alert>}
      {m.rented_until && <Alert tone="success">Rented until {dateTime(m.rented_until)}. It runs only the renter's jobs until then, and the rental pays you by the hour.</Alert>}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader title="Resources" description={m.connected ? `Live from heartbeats · updated ${ago(m.last_heartbeat)}` : 'Last reported values'} />
          <div className="space-y-4 p-5">
            <ResourceBar label="CPU usage" used={m.connected ? m.cpu_usage : 0} detail={m.connected ? `${m.cpu_usage.toFixed(1)}%` : '—'} />
            <ResourceBar label="RAM in use" used={m.connected ? m.ram_usage : 0} detail={m.connected ? `${bytes(m.available_ram)} available of ${bytes(m.total_ram)}` : bytes(m.total_ram)} />
            <dl className="grid grid-cols-1 gap-x-6 gap-y-3 pt-2 text-sm sm:grid-cols-2">
              {[
                ['CPU model', m.cpu_model || '—'],
                ['CPU threads', m.cpu_cores || '—'],
                ['RAM capacity', bytes(m.total_ram)],
                ['Available RAM', m.connected ? bytes(m.available_ram) : '—'],
                ['Operating system', m.operating_system || '—'],
                ['GPU', m.gpu_info || 'None detected'],
                ['Contribution', m.is_sharing && m.connected ? `${m.cpu_cores} threads, up to your limits` : 'Not contributing'],
                ['Current task', m.current_workload ? WORKLOAD_LABEL[m.current_workload] ?? m.current_workload : 'Idle'],
                ['Worker version', m.worker_version || '—'],
                ['Last heartbeat', ago(m.last_heartbeat)],
              ].map(([k, v]) => (
                <div key={String(k)} className="flex justify-between gap-4 border-b border-line/60 pb-2">
                  <dt className="text-muted">{k}</dt>
                  <dd className="truncate text-right">{v}</dd>
                </div>
              ))}
            </dl>
          </div>
        </Card>

        <div className="space-y-6">
          <Card className="p-5">
            <div className="grid grid-cols-2 gap-4">
              <Stat label="Tasks completed" value={m.tasks_completed} />
              <Stat label="Credits earned" value={credits(m.credits_earned)} />
            </div>
            <div className="mt-4 space-y-2 border-t border-line pt-4">
              <div className="flex items-center justify-between text-sm"><span className="text-muted">Reputation</span><Reputation score={m.reputation} verified={m.verified_tasks} /></div>
              {m.failed_verifications > 0 && <p className="text-xs text-danger">{m.failed_verifications} failed verification{m.failed_verifications === 1 ? '' : 's'}</p>}
              <div>
                <p className="mb-1.5 text-sm text-muted">Can run</p>
                <CapabilityChips caps={m.capabilities} />
              </div>
            </div>
          </Card>
          <Card>
            <CardHeader title="Manage" />
            <div className="space-y-2 p-5">
              <Button variant="secondary" className="h-auto min-h-9 w-full justify-start whitespace-normal py-2 text-left" onClick={() => setConfirm('key')}><KeyRound className="h-4 w-4" /> Generate new connect key</Button>
              <Button variant="danger" className="h-auto min-h-9 w-full justify-start whitespace-normal py-2 text-left" onClick={() => setConfirm('remove')}><Trash2 className="h-4 w-4" /> Remove machine</Button>
            </div>
          </Card>
        </div>
      </div>

      <ListingCard machine={m} onSaved={reload} />

      <Card>
        <CardHeader title="Completed computational tasks" description="Most recent 25 tasks run on this machine" />
        {m.recent_tasks.length === 0 ? (
          <EmptyState icon={ListChecks} title="No tasks yet" description="Tasks appear here once the machine is online and sharing." />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead className="border-b border-line">
                <tr><th className="th">Task</th><th className="th">Source</th><th className="th">Status</th><th className="th text-right">Run time</th><th className="th text-right">Credits</th><th className="th">Finished</th></tr>
              </thead>
              <tbody className="divide-y divide-line">
                {m.recent_tasks.map((t) => (
                  <tr key={t.task_id}>
                    <td className="td">{WORKLOAD_LABEL[t.workload_type] ?? t.workload_type}</td>
                    <td className="td text-muted">{t.job_kind === 'borrow' ? 'Borrowed by a peer' : 'Network contribution'}</td>
                    <td className="td"><Badge tone={t.status === 'completed' ? 'success' : t.status === 'failed' ? 'danger' : t.status === 'cancelled' ? 'warning' : 'accent'}>{t.status}</Badge></td>
                    <td className="td text-right tabular-nums text-muted">{t.duration_ms != null ? `${Math.round(t.duration_ms)} ms` : '—'}</td>
                    <td className="td text-right tabular-nums">{t.credits_earned ? <span className="text-success">+{credits(t.credits_earned)}</span> : <span className="text-muted">—</span>}</td>
                    <td className="td text-muted">{dateTime(t.completed_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <ConfirmDialog
        open={confirm === 'key'}
        title="Generate a new connect key?"
        message="The current key stops working immediately and any worker using it is disconnected. You will need to restart the worker with the new key."
        confirmLabel="Generate key"
        loading={busy}
        onConfirm={rotate}
        onClose={() => setConfirm(null)}
      />
      <ConfirmDialog
        open={confirm === 'remove'}
        title={`Remove ${m.name}?`}
        message="The machine is disconnected and removed from your account. Credits it already earned stay in your balance. This cannot be undone."
        confirmLabel="Remove machine"
        danger
        loading={busy}
        onConfirm={remove}
        onClose={() => setConfirm(null)}
      />
      <Dialog open={!!newKey} onClose={() => setNewKey(null)} title="New connect key" wide footer={<Button onClick={() => setNewKey(null)}>Done</Button>}>
        {newKey && <ConnectInstructions connectKey={newKey} />}
      </Dialog>
    </div>
  );
}
