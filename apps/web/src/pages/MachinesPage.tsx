import { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { ChevronRight, Cpu, Plus } from 'lucide-react';
import { Alert, Button, Card, Dialog, EmptyState, ErrorState, Field, LoadingBlock, PageHeader, Toggle } from '@/components/ui';
import { ConnectInstructions, MachineBadges, ResourceBar } from '@/components/domain';
import { CapabilityChips } from '@/components/market';
import { useApi } from '@/hooks/useApi';
import { endpoints, errorMessage, type Machine } from '@/lib/api';
import { ago, bytes, credits, rate } from '@/lib/format';
import { toast, useSession } from '@/lib/store';

export function AddMachineDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const bump = useSession((s) => s.bump);
  const [name, setName] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [key, setKey] = useState<string | null>(null);

  useEffect(() => {
    if (open) {
      setName('');
      setKey(null);
      setError(null);
    }
  }, [open]);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim()) {
      setError('Give the machine a name, e.g. "Home desktop".');
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const res = await endpoints.addMachine(name.trim());
      setKey(res.connect_key);
      bump();
      toast.success(`${res.machine.name} registered. Run the worker to connect it.`);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog open={open} onClose={onClose} title={key ? 'Connect your machine' : 'Add a machine'} wide={!!key} footer={key ? <Button onClick={onClose}>Done</Button> : undefined}>
      {key ? (
        <ConnectInstructions connectKey={key} />
      ) : (
        <form onSubmit={submit} className="space-y-4">
          <p className="text-sm text-muted">
            Registering creates a secure connect key. The machine shows as online only when the LendR worker is running on it.
          </p>
          <Field label="Machine name" hint="Only you see this name. Other members see an anonymous ID." htmlFor="machine-name">
            <input id="machine-name" className="input" maxLength={60} value={name} onChange={(e) => setName(e.target.value)} placeholder="Home desktop" autoFocus />
          </Field>
          {error && <Alert tone="error">{error}</Alert>}
          <div className="flex justify-end gap-2">
            <Button type="button" variant="secondary" onClick={onClose}>Cancel</Button>
            <Button type="submit" loading={busy}>Register machine</Button>
          </div>
        </form>
      )}
    </Dialog>
  );
}

export function SharingToggle({ machine }: { machine: Machine }) {
  const bump = useSession((s) => s.bump);
  const [busy, setBusy] = useState(false);
  const change = async (next: boolean) => {
    setBusy(true);
    try {
      await endpoints.setSharing(machine.id, next);
      toast.success(next ? `${machine.name} is now sharing.` : `${machine.name} stopped sharing.`);
      bump();
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="flex items-center gap-2">
      <span className="text-xs text-muted">Share</span>
      <Toggle label={`Share ${machine.name}`} checked={machine.is_sharing} disabled={busy} onChange={change} />
    </div>
  );
}

const HOW_IT_WORKS = [
  ['Register', 'Add a machine to get a one-time connect key.'],
  ['Connect', 'Run the LendR worker with the key. It reports hardware and sends heartbeats.'],
  ['Share', 'Turn on sharing. Your machine is listed in the marketplace and starts receiving verified tasks.'],
  ['Earn', 'Each verified task earns credits. 1,000 lifetime credits unlocks borrowing.'],
];

export function MachinesPage() {
  const [params, setParams] = useSearchParams();
  const [adding, setAdding] = useState(params.get('add') === '1');
  const { data, error, loading, reload } = useApi(endpoints.machines);

  const close = () => {
    setAdding(false);
    if (params.get('add')) setParams({});
  };

  return (
    <div>
      <PageHeader
        title="My Machines"
        description="Connect your computers to LendR and contribute their unused CPU and RAM."
        action={<Button onClick={() => setAdding(true)}><Plus className="h-4 w-4" /> Add machine</Button>}
      />
      <AddMachineDialog open={adding} onClose={close} />

      {loading ? (
        <Card><LoadingBlock /></Card>
      ) : error ? (
        <Card><ErrorState message={error} onRetry={reload} /></Card>
      ) : !data?.length ? (
        <Card>
          <EmptyState icon={Cpu} title="Connect your first machine" description="It takes about two minutes." action={<Button onClick={() => setAdding(true)}><Plus className="h-4 w-4" /> Add machine</Button>} />
          <div className="grid gap-px border-t border-line bg-line sm:grid-cols-4">
            {HOW_IT_WORKS.map(([t, d], i) => (
              <div key={t} className="bg-card p-4">
                <p className="text-sm font-medium"><span className="text-muted">{i + 1}.</span> {t}</p>
                <p className="mt-1 text-xs text-muted">{d}</p>
              </div>
            ))}
          </div>
        </Card>
      ) : (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          {data.map((m) => (
            <Card key={m.id} className="flex flex-col">
              <div className="flex items-start justify-between gap-3 border-b border-line px-5 py-4">
                <div className="min-w-0">
                  <Link to={`/machines/${m.id}`} className="block truncate text-sm font-semibold hover:text-accent">{m.name}</Link>
                  <p className="truncate text-xs text-muted">{m.ever_connected ? m.operating_system : 'Never connected'} · <span className="font-mono">{m.public_id}</span></p>
                </div>
                <MachineBadges machine={m} />
              </div>
              {m.ever_connected ? (
                <div className="flex-1 space-y-3 px-5 py-4">
                  <p className="truncate text-xs text-muted">{m.cpu_model} · {m.cpu_cores} threads{m.gpu_info ? ` · ${m.gpu_info}` : ''}</p>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <CapabilityChips caps={m.capabilities} limit={5} />
                    <span className="text-xs text-muted">
                      {rate(m.rate_multiplier)} rate{m.hourly_rate != null ? ` · ${credits(m.hourly_rate)}/h` : ''}{m.visibility === 'circle' ? ' · circle only' : ''}
                    </span>
                  </div>
                  <ResourceBar label="CPU usage" used={m.connected ? m.cpu_usage : 0} detail={m.connected ? `${m.cpu_usage.toFixed(0)}%` : '—'} />
                  <ResourceBar label="RAM in use" used={m.connected ? m.ram_usage : 0} detail={m.connected ? `${bytes(m.available_ram)} free of ${bytes(m.total_ram)}` : bytes(m.total_ram)} />
                  <div className="grid grid-cols-3 gap-3 pt-1 text-xs">
                    <div><p className="text-muted">Tasks done</p><p className="mt-0.5 text-sm font-medium tabular-nums">{m.tasks_completed}</p></div>
                    <div><p className="text-muted">Credits earned</p><p className="mt-0.5 text-sm font-medium tabular-nums">{credits(m.credits_earned)}</p></div>
                    <div><p className="text-muted">Last heartbeat</p><p className="mt-0.5 text-sm font-medium">{ago(m.last_heartbeat)}</p></div>
                  </div>
                </div>
              ) : (
                <div className="flex-1 px-5 py-4">
                  <Alert tone="info">Waiting for the worker. Run it with this machine’s connect key. Lost the key? Open the machine to generate a new one.</Alert>
                </div>
              )}
              <div className="flex items-center justify-between border-t border-line px-5 py-3">
                <SharingToggle machine={m} />
                <Link to={`/machines/${m.id}`} className="flex items-center gap-1 text-xs text-muted hover:text-fg">Details <ChevronRight className="h-3.5 w-3.5" /></Link>
              </div>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}
