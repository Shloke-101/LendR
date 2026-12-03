import { useState } from 'react';
import { Link } from 'react-router-dom';
import { Clock } from 'lucide-react';
import { Badge, Button, Card, CardHeader, ConfirmDialog, EmptyState, ErrorState, LoadingBlock, PageHeader, Progress } from '@/components/ui';
import { useApi } from '@/hooks/useApi';
import { endpoints, errorMessage, type Rental } from '@/lib/api';
import { credits, dateTime, toDate } from '@/lib/format';
import { toast, useSession } from '@/lib/store';

export function RentalsPage() {
  const bump = useSession((s) => s.bump);
  const { data, error, loading, reload } = useApi(endpoints.rentals);
  const [ending, setEnding] = useState<Rental | null>(null);
  const [busy, setBusy] = useState(false);

  const end = async () => {
    if (!ending) return;
    setBusy(true);
    try {
      const r = await endpoints.endRental(ending.id);
      toast.success(`Rental ended. ${credits(r.charged)} credits charged, ${credits(r.reserved - r.charged)} refunded.`);
      bump();
      void reload();
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(false);
      setEnding(null);
    }
  };

  const renting = (data ?? []).filter((r) => r.role === 'renter');
  const owning = (data ?? []).filter((r) => r.role === 'owner');

  return (
    <div className="space-y-6">
      <PageHeader
        title="Rentals"
        description="Book a whole machine by the hour. While it is yours it runs only your jobs, with no per-task charge, and you pay only for the minutes used."
        action={<Link to="/marketplace?view=machines"><Button variant="secondary">Find a machine to rent</Button></Link>}
      />
      {loading ? (
        <LoadingBlock />
      ) : error ? (
        <Card><ErrorState message={error} onRetry={reload} /></Card>
      ) : (
        <>
          <RentalTable title="Machines you rented" rows={renting} onEnd={setEnding} empty="You haven't rented a machine yet. Look for the Rent button in the marketplace." />
          <RentalTable title="Rentals of your machines" rows={owning} onEnd={setEnding} empty="Turn on hourly rentals in a machine's marketplace listing to let others book it." />
        </>
      )}
      <ConfirmDialog
        open={!!ending}
        title="End this rental now?"
        message={ending ? `The renter pays for the time used so far (about ${credits(ending.cost_so_far)} credits) and the rest of the ${credits(ending.reserved)} reserved is refunded.` : ''}
        confirmLabel="End rental"
        danger
        loading={busy}
        onConfirm={end}
        onClose={() => setEnding(null)}
      />
    </div>
  );
}

function RentalTable({ title, rows, onEnd, empty }: { title: string; rows: Rental[]; onEnd: (r: Rental) => void; empty: string }) {
  return (
    <Card>
      <CardHeader title={title} />
      {rows.length === 0 ? (
        <EmptyState icon={Clock} title="Nothing here yet" description={empty} />
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full">
            <thead className="border-b border-line">
              <tr><th className="th">Machine</th><th className="th">Status</th><th className="th">Time</th><th className="th text-right">Rate</th><th className="th text-right">Cost</th><th className="th" /></tr>
            </thead>
            <tbody className="divide-y divide-line">
              {rows.map((r) => {
                const start = toDate(r.starts_at).getTime();
                const endAt = toDate(r.ends_at).getTime();
                const pct = r.status === 'active' ? Math.min(100, ((Date.now() - start) / (endAt - start)) * 100) : 100;
                return (
                  <tr key={r.id}>
                    <td className="td">
                      <Link to={r.role === 'owner' ? `/machines/${r.machine_id}` : `/marketplace/${r.machine_id}`} className="font-mono text-sm hover:text-accent">{r.machine_public_id}</Link>
                      {r.machine_name && <p className="text-xs text-muted">{r.machine_name}</p>}
                    </td>
                    <td className="td"><Badge tone={r.status === 'active' ? 'accent' : 'neutral'} dot>{r.status === 'active' ? 'Active' : r.status === 'ended_early' ? 'Ended early' : 'Completed'}</Badge></td>
                    <td className="td min-w-[12rem]">
                      <Progress value={pct} className="h-1.5" />
                      <p className="mt-1 text-xs text-muted">{r.hours} h · {r.status === 'active' ? `until ${dateTime(r.ends_at)}` : `ended ${dateTime(r.ended_at)}`}</p>
                    </td>
                    <td className="td text-right tabular-nums text-muted">{credits(r.hourly_rate)}/h</td>
                    <td className="td text-right tabular-nums">
                      {credits(r.status === 'active' ? r.cost_so_far : r.charged)}
                      <p className="text-xs text-muted">of {credits(r.reserved)} {r.status === 'active' ? 'reserved' : 'booked'}</p>
                    </td>
                    <td className="td text-right">{r.status === 'active' && <Button size="sm" variant="secondary" onClick={() => onEnd(r)}>End now</Button>}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}
