import { useState } from 'react';
import { Link } from 'react-router-dom';
import { Coins } from 'lucide-react';
import { Button, Card, CardHeader, EmptyState, ErrorState, LoadingBlock, PageHeader, Stat, Tabs } from '@/components/ui';
import { ContributionJourney, TxTypeBadge } from '@/components/domain';
import { useApi } from '@/hooks/useApi';
import { endpoints, type TxType } from '@/lib/api';
import { credits, dateTime } from '@/lib/format';
import { cn } from '@/lib/utils';

const PAGE = 25;

export function CreditsPage() {
  const summary = useApi(endpoints.credits);
  const [type, setType] = useState<'all' | TxType>('all');
  const [offset, setOffset] = useState(0);
  const txs = useApi(() => endpoints.transactions({ type: type === 'all' ? undefined : type, limit: PAGE, offset }), [type, offset]);
  const s = summary.data;
  const page = txs.data;

  return (
    <div className="space-y-6">
      <PageHeader title="Credits" description="Every change to your balance, and why it happened. Credits move only when verified work is settled." />

      <Card>
        {summary.loading ? (
          <LoadingBlock />
        ) : summary.error || !s ? (
          <ErrorState message={summary.error ?? ''} onRetry={summary.reload} />
        ) : (
          <div className="grid grid-cols-1 gap-6 p-5 lg:grid-cols-[1.2fr_1fr]">
            <div className="grid grid-cols-2 gap-5 sm:grid-cols-4">
              <Stat label="Available" value={credits(s.available)} />
              <Stat label="Reserved" value={credits(s.reserved)} hint="Held for running jobs" />
              <Stat label="Lifetime earned" value={credits(s.lifetime_earned)} />
              <Stat label="Lifetime spent" value={credits(s.lifetime_spent)} />
            </div>
            <div className="rounded-md border border-line bg-bg p-4">
              <ContributionJourney summary={s} compact />
            </div>
          </div>
        )}
      </Card>

      <Card>
        <CardHeader
          title="Transaction history"
          description={s ? `Earn ${s.platform_reward_per_task} credits per verified network task. Borrowing costs ${s.borrow_credits_per_task} credits per task.` : undefined}
        />
        <div className="px-5 pt-2">
          <Tabs
            value={type}
            onChange={(v) => { setType(v); setOffset(0); }}
            options={[
              { value: 'all', label: 'All' },
              { value: 'earn', label: 'Earned' },
              { value: 'reserve', label: 'Reserved' },
              { value: 'spend', label: 'Spent' },
              { value: 'refund', label: 'Refunded' },
            ]}
          />
        </div>
        {txs.loading ? (
          <LoadingBlock />
        ) : txs.error ? (
          <ErrorState message={txs.error} onRetry={txs.reload} />
        ) : !page?.items.length ? (
          <EmptyState icon={Coins} title="No transactions yet" description="Share a machine and your first earnings will appear here." action={<Link to="/machines"><Button size="sm" variant="secondary">Go to My Machines</Button></Link>} />
        ) : (
          <>
            <div className="overflow-x-auto">
              <table className="w-full">
                <thead className="border-b border-line">
                  <tr>
                    <th className="th">Date</th>
                    <th className="th">Description</th>
                    <th className="th">Type</th>
                    <th className="th text-right">Earned</th>
                    <th className="th text-right">Spent</th>
                    <th className="th">Job</th>
                    <th className="th text-right">Balance after</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {page.items.map((t) => {
                    const plus = t.available_change > 0;
                    return (
                      <tr key={t.id}>
                        <td className="td text-muted">{dateTime(t.created_at)}</td>
                        <td className="td min-w-[16rem] whitespace-normal">{t.description}</td>
                        <td className="td"><TxTypeBadge type={t.type} /></td>
                        <td className="td text-right tabular-nums">{plus ? <span className="text-success">+{credits(t.amount)}</span> : <span className="text-muted">—</span>}</td>
                        <td className="td text-right tabular-nums">
                          {t.type === 'reserve' ? <span className="text-warning">−{credits(t.amount)}</span> : t.type === 'spend' ? <span title="Paid from reserved credits">{credits(t.amount)} <span className="text-xs text-muted">from reserve</span></span> : <span className="text-muted">—</span>}
                        </td>
                        <td className="td">{t.job_id ? <Link to={`/jobs/${t.job_id}`} className="font-mono text-xs text-accent hover:underline">{t.job_id.slice(0, 8)}</Link> : <span className="text-muted">—</span>}</td>
                        <td className={cn('td text-right font-medium tabular-nums')}>
                          {credits(t.available_after)}
                          {t.reserved_after > 0 && <span className="block text-xs font-normal text-muted">{credits(t.reserved_after)} reserved</span>}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <div className="flex items-center justify-between border-t border-line px-5 py-3 text-xs text-muted">
              <span>{offset + 1}–{offset + page.items.length} of {page.total}</span>
              <div className="flex gap-2">
                <Button size="sm" variant="secondary" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>Previous</Button>
                <Button size="sm" variant="secondary" disabled={offset + PAGE >= page.total} onClick={() => setOffset(offset + PAGE)}>Next</Button>
              </div>
            </div>
          </>
        )}
      </Card>
    </div>
  );
}
