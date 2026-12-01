import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { Lock, Store } from 'lucide-react';
import { Alert, Badge, Card, EmptyState, ErrorState, LoadingBlock, PageHeader } from '@/components/ui';
import { useApi } from '@/hooks/useApi';
import { endpoints } from '@/lib/api';
import { ago, bytes } from '@/lib/format';
import { useSession } from '@/lib/store';
import { cn } from '@/lib/utils';

const CORE_OPTIONS = [0, 2, 4, 8, 16];
const RAM_OPTIONS = [0, 2, 4, 8, 16, 32];

export function MarketplacePage() {
  const navigate = useNavigate();
  const profile = useSession((s) => s.profile);
  const [minCores, setMinCores] = useState(0);
  const [minRam, setMinRam] = useState(0);
  const [gpu, setGpu] = useState(false);
  const [availableOnly, setAvailableOnly] = useState(false);
  const filtersKey = `${minCores}-${minRam}-${gpu}-${availableOnly}`;
  const { data, error, loading, reload } = useApi(
    () => endpoints.market({ min_cores: minCores || undefined, min_ram_gb: minRam || undefined, gpu: gpu || undefined, available_only: availableOnly || undefined }),
    [filtersKey],
  );
  const filtering = minCores > 0 || minRam > 0 || gpu || availableOnly;

  return (
    <div>
      <PageHeader
        title="Compute Marketplace"
        description="Machines other members are sharing right now. Offline machines are never listed, and owners stay anonymous."
      />

      {profile && !profile.borrow_unlocked && (
        <Alert tone="info" className="mb-4">
          <span className="inline-flex items-center gap-1.5"><Lock className="h-3.5 w-3.5" /> You can browse, but borrowing unlocks after you earn 1,000 credits.</span>{' '}
          <Link to="/machines" className="underline">Share a machine</Link> to start earning.
        </Alert>
      )}

      <Card className="mb-4 flex flex-wrap items-end gap-4 p-4">
        <label className="min-w-[8rem]">
          <span className="label">CPU threads</span>
          <select className="input" value={minCores} onChange={(e) => setMinCores(Number(e.target.value))}>
            {CORE_OPTIONS.map((c) => <option key={c} value={c}>{c === 0 ? 'Any' : `${c}+ threads`}</option>)}
          </select>
        </label>
        <label className="min-w-[8rem]">
          <span className="label">Available RAM</span>
          <select className="input" value={minRam} onChange={(e) => setMinRam(Number(e.target.value))}>
            {RAM_OPTIONS.map((r) => <option key={r} value={r}>{r === 0 ? 'Any' : `${r}+ GB`}</option>)}
          </select>
        </label>
        <label className="flex h-10 items-center gap-2 text-sm text-muted">
          <input type="checkbox" className="h-4 w-4 accent-accent" checked={gpu} onChange={(e) => setGpu(e.target.checked)} /> Has GPU
        </label>
        <label className="flex h-10 items-center gap-2 text-sm text-muted">
          <input type="checkbox" className="h-4 w-4 accent-accent" checked={availableOnly} onChange={(e) => setAvailableOnly(e.target.checked)} /> Idle now
        </label>
        {filtering && (
          <button className="h-10 text-sm text-accent hover:underline" onClick={() => { setMinCores(0); setMinRam(0); setGpu(false); setAvailableOnly(false); }}>
            Clear filters
          </button>
        )}
        <p className="ml-auto h-10 text-xs leading-10 text-muted">{data ? `${data.length} machine${data.length === 1 ? '' : 's'} listed` : ''}</p>
      </Card>

      <Card>
        {loading ? (
          <LoadingBlock label="Finding machines…" />
        ) : error ? (
          <ErrorState message={error} onRetry={reload} />
        ) : !data?.length ? (
          <EmptyState
            icon={Store}
            title={filtering ? 'No machines match these filters' : 'No machines are being shared right now'}
            description={filtering ? 'Try loosening the filters.' : 'When another member connects a machine and turns on sharing, it appears here automatically.'}
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead className="border-b border-line">
                <tr>
                  <th className="th">Machine</th>
                  <th className="th">CPU</th>
                  <th className="th text-right">Threads</th>
                  <th className="th text-right">RAM free / total</th>
                  <th className="th">GPU</th>
                  <th className="th">Status</th>
                  <th className="th text-right">Est. cost</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {data.map((m) => (
                  <tr key={m.id} onClick={() => navigate(`/marketplace/${m.id}`)} className="cursor-pointer hover:bg-panel/60">
                    <td className="td">
                      <Link to={`/marketplace/${m.id}`} className="font-mono text-sm text-fg hover:text-accent" onClick={(e) => e.stopPropagation()}>{m.public_id}</Link>
                      <p className="text-xs text-muted">{m.operating_system}</p>
                    </td>
                    <td className="td max-w-[16rem] truncate text-muted" title={m.cpu_model}>{m.cpu_model}</td>
                    <td className="td text-right tabular-nums">{m.available_cores}<span className="text-muted"> / {m.cpu_cores}</span></td>
                    <td className="td text-right tabular-nums">{bytes(m.available_ram)}<span className="text-muted"> / {bytes(m.total_ram)}</span></td>
                    <td className="td text-muted">{m.gpu_available ? <span title={m.gpu_info ?? ''}>Yes</span> : '—'}</td>
                    <td className="td">
                      <div className="flex items-center gap-2">
                        <Badge tone={m.available_now ? 'success' : 'warning'} dot>{m.available_now ? 'Idle' : 'Busy'}</Badge>
                        <span className="text-xs text-muted">{ago(m.last_heartbeat)}</span>
                      </div>
                    </td>
                    <td className={cn('td text-right tabular-nums')}>{m.credits_per_task}<span className="text-xs text-muted"> credits/task</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
      <p className="mt-3 text-xs text-muted">
        “Threads” free is estimated from the machine’s live CPU usage. Pricing is a flat rate per task, paid to the machine’s owner only after the result is verified.
      </p>
    </div>
  );
}
