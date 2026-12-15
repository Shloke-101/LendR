import { useMemo, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { Clock, Store } from 'lucide-react';
import { Alert, Badge, Button, Card, EmptyState, ErrorState, LoadingBlock, PageHeader, Stat, Tabs } from '@/components/ui';
import { CapabilityChips, PriceTag, RentDialog, Reputation, ServiceCard, TierBadge, TrustNote } from '@/components/market';
import { useApi } from '@/hooks/useApi';
import { endpoints, type MarketMachine } from '@/lib/api';
import { ago, bytes, CAPABILITY_LABEL, credits } from '@/lib/format';
import { useSession } from '@/lib/store';
import { cn } from '@/lib/utils';

type View = 'services' | 'machines';
const CATEGORY_ORDER = ['Video & 3D', 'Photos & images', 'Audio & AI', 'Machine learning', 'Benchmarks & maths'];

export function MarketplacePage() {
  const [params, setParams] = useSearchParams();
  const view: View = params.get('view') === 'machines' ? 'machines' : 'services';
  const profile = useSession((s) => s.profile);
  const network = useApi(endpoints.network);

  return (
    <div>
      <PageHeader
        title="Marketplace"
        description="Use other people's computers to get your work done."
      />

      <div className="card mb-6 grid grid-cols-2 overflow-hidden sm:grid-cols-4">
        {[
          ['Machines online', network.data?.connected_machines],
          ['Sharing now', network.data?.sharing_machines],
          ['Idle CPU threads', network.data?.available_cores],
          ['Jobs done today', network.data?.completed_jobs_24h],
        ].map(([label, value], i) => (
          <Stat
            key={label as string}
            className={cn('border-line px-5 py-4', i % 2 === 0 && 'border-r', i < 2 && 'border-b sm:border-b-0', i === 1 && 'sm:border-r', i === 2 && 'sm:border-r')}
            label={label as string}
            value={value ?? '—'}
          />
        ))}
      </div>

      {profile && !profile.borrow_unlocked && (
        <Alert tone="info" className="mb-4">
          You need 1,000 credits before you can borrow. <Link to="/machines" className="underline">Share a machine</Link> to earn them.
        </Alert>
      )}

      <div className="mb-4">
        <Tabs
          value={view}
          onChange={(v) => setParams(v === 'services' ? {} : { view: v })}
          options={[
            { value: 'services', label: 'Services' },
            { value: 'machines', label: 'Machines' },
          ]}
        />
      </div>
      {view === 'services' ? <Services /> : <Machines />}
    </div>
  );
}

function Services() {
  const { data, error, loading, reload } = useApi(endpoints.workloads);
  const [category, setCategory] = useState<string>('all');
  const categories = useMemo(() => {
    const present = new Set((data ?? []).map((w) => w.category));
    return CATEGORY_ORDER.filter((c) => present.has(c));
  }, [data]);

  if (loading) return <LoadingBlock label="Loading services…" />;
  if (error) return <Card><ErrorState message={error} onRetry={reload} /></Card>;
  const items = (data ?? []).filter((w) => category === 'all' || w.category === category);
  const grouped = category === 'all' ? categories.map((c) => [c, items.filter((w) => w.category === c)] as const) : [[category, items] as const];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap gap-2">
        {['all', ...categories].map((c) => (
          <button
            key={c}
            onClick={() => setCategory(c)}
            className={`h-7 rounded-md border px-2.5 text-xs font-medium transition-colors duration-fast ${category === c ? 'border-line-strong bg-card-hover text-fg' : 'border-line text-muted hover:border-line-strong hover:text-fg'}`}
          >
            {c === 'all' ? 'All services' : c}
          </button>
        ))}
      </div>
      {grouped.map(([cat, list]) =>
        list.length ? (
          <section key={cat}>
            <h2 className="eyebrow mb-3">{cat}</h2>
            <div className="stagger grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
              {list.map((w) => <ServiceCard key={w.workload_type} w={w} />)}
            </div>
          </section>
        ) : null,
      )}
      <TrustNote text="Prices are the market rate per unit. Each machine's owner sets a multiplier (for example 0.8× or 1.5×), and you choose the most you will pay. You are charged only for verified work, and anything unused is refunded." />
    </div>
  );
}

const CAPS = ['', 'gpu', 'ffmpeg', 'blender', 'whisper', 'pillow', 'numpy'];

function Machines() {
  const navigate = useNavigate();
  const [capability, setCapability] = useState('');
  const [maxRate, setMaxRate] = useState(5);
  const [rentable, setRentable] = useState(false);
  const [availableOnly, setAvailableOnly] = useState(false);
  const [sort, setSort] = useState('recommended');
  const [renting, setRenting] = useState<MarketMachine | null>(null);
  const key = `${capability}-${maxRate}-${rentable}-${availableOnly}-${sort}`;
  const { data, error, loading, reload } = useApi(
    () =>
      endpoints.market({
        capability: capability === 'gpu' ? undefined : capability || undefined,
        gpu: capability === 'gpu' || undefined,
        max_rate: maxRate < 5 ? maxRate : undefined,
        rentable: rentable || undefined,
        available_only: availableOnly || undefined,
        sort,
      }),
    [key],
  );
  const filtering = capability || maxRate < 5 || rentable || availableOnly;

  return (
    <>
      <Card className="mb-4 flex flex-wrap items-end gap-4 p-4">
        <label className="min-w-[9rem]">
          <span className="label">Can run</span>
          <select className="input" value={capability} onChange={(e) => setCapability(e.target.value)}>
            {CAPS.map((c) => <option key={c} value={c}>{c ? CAPABILITY_LABEL[c] : 'Anything'}</option>)}
          </select>
        </label>
        <label className="min-w-[10rem]">
          <span className="label">Max price: {maxRate >= 5 ? 'any' : `${maxRate}×`}</span>
          <input type="range" min={0.25} max={5} step={0.25} value={maxRate} onChange={(e) => setMaxRate(Number(e.target.value))} className="h-10 w-full accent-accent" />
        </label>
        <label className="min-w-[9rem]">
          <span className="label">Sort by</span>
          <select className="input" value={sort} onChange={(e) => setSort(e.target.value)}>
            <option value="recommended">Recommended</option>
            <option value="price">Lowest price</option>
            <option value="power">Most powerful</option>
            <option value="reputation">Best reputation</option>
          </select>
        </label>
        <label className="flex h-10 items-center gap-2 text-sm text-muted">
          <input type="checkbox" className="h-4 w-4 accent-accent" checked={rentable} onChange={(e) => setRentable(e.target.checked)} /> Rentable by the hour
        </label>
        <label className="flex h-10 items-center gap-2 text-sm text-muted">
          <input type="checkbox" className="h-4 w-4 accent-accent" checked={availableOnly} onChange={(e) => setAvailableOnly(e.target.checked)} /> Idle now
        </label>
        {filtering && (
          <button className="h-10 text-sm text-accent hover:underline" onClick={() => { setCapability(''); setMaxRate(5); setRentable(false); setAvailableOnly(false); }}>
            Clear
          </button>
        )}
        <p className="ml-auto h-10 text-xs leading-10 text-muted">{data ? `${data.length} machine${data.length === 1 ? '' : 's'}` : ''}</p>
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
            description={filtering ? 'Try fewer filters.' : undefined}
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead className="border-b border-line">
                <tr>
                  <th className="th">Machine</th>
                  <th className="th">Hardware</th>
                  <th className="th">Can run</th>
                  <th className="th">Reputation</th>
                  <th className="th">Price</th>
                  <th className="th">Status</th>
                  <th className="th" />
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {data.map((m) => (
                  <tr key={m.id} onClick={() => navigate(`/marketplace/${m.id}`)} className="cursor-pointer transition-colors duration-fast hover:bg-card">
                    <td className="td">
                      <Link to={`/marketplace/${m.id}`} className="font-mono text-sm text-fg hover:text-accent" onClick={(e) => e.stopPropagation()}>{m.public_id}</Link>
                      <p className="text-xs text-muted">{m.operating_system}{m.circle_name ? ` · ${m.circle_name}` : ''}</p>
                    </td>
                    <td className="td max-w-[15rem]">
                      <p className="truncate text-sm" title={m.cpu_model}>{m.cpu_cores} threads · {bytes(m.total_ram)}</p>
                      <p className="truncate text-xs text-muted" title={m.gpu_info ?? m.cpu_model}>{m.gpu_info ?? m.cpu_model}</p>
                    </td>
                    <td className="td min-w-[12rem] whitespace-normal"><CapabilityChips caps={m.capabilities} limit={4} /></td>
                    <td className="td"><Reputation score={m.reputation} verified={m.verified_tasks} /></td>
                    <td className="td">
                      <div className="flex flex-wrap items-center gap-1.5"><PriceTag multiplier={m.rate_multiplier} /><TierBadge tier={m.device_tier} label={m.device_tier_label} /></div>
                      {m.hourly_rate != null && <p className="mt-1 text-xs text-muted">{credits(m.hourly_rate)}/h to rent</p>}
                    </td>
                    <td className="td">
                      <div className="flex items-center gap-2">
                        {m.rented_by_you ? <Badge tone="accent" dot>Rented by you</Badge> : <Badge tone={m.available_now ? 'success' : 'warning'} dot>{m.available_now ? 'Idle' : 'Busy'}</Badge>}
                        <span className="hidden text-xs text-muted lg:inline">{ago(m.last_heartbeat)}</span>
                      </div>
                    </td>
                    <td className="td text-right" onClick={(e) => e.stopPropagation()}>
                      {m.rentable && (
                        <Button size="sm" variant="secondary" onClick={() => setRenting(m)}><Clock className="h-3.5 w-3.5" />Rent</Button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
      <p className="mt-3 text-xs text-muted">Owners stay anonymous. A machine's price multiplier applies to every service's market rate; rented machines are hidden until the rental ends.</p>
      {renting && <RentDialog machine={renting} open onClose={() => setRenting(null)} />}
    </>
  );
}
