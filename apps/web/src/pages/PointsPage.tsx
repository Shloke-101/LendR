import { Coins, Lock, ShieldCheck, Unlock } from 'lucide-react';
import { Badge } from '@/components/ui/badge';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { useAppStore } from '@/store/useAppStore';

export function PointsPage() {
  const { pointsBalance, pointsHistory } = useAppStore();

  const spendable = pointsBalance?.spendable_balance ?? 0;
  const lifetimeEarned = pointsBalance?.lifetime_earned ?? 0;
  const lifetimeSpent = pointsBalance?.lifetime_spent ?? 0;
  const reserved = pointsBalance?.reserved_balance ?? 0;
  const threshold = pointsBalance?.borrow_unlock_threshold ?? 1000;
  const progress = pointsBalance?.progress_percent ?? 0;
  const unlocked = pointsBalance?.borrow_unlocked ?? false;

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-white">LendR Points</h1>
          <p className="text-sm text-slate-400">
            Auditable internal credit ledger (non-crypto) earned strictly from verified work.
          </p>
        </div>
        <Badge tone={unlocked ? 'success' : 'accent'}>
          {unlocked ? (
            <>
              <Unlock className="h-3.5 w-3.5" /> Borrowing Unlocked
            </>
          ) : (
            <>
              <Lock className="h-3.5 w-3.5" /> {Math.max(0, threshold - lifetimeEarned)} LP to
              Unlock
            </>
          )}
        </Badge>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {[
          { label: 'Spendable Balance', value: spendable },
          { label: 'Lifetime Earned', value: lifetimeEarned },
          { label: 'Lifetime Spent', value: lifetimeSpent },
          { label: 'Reserved Balance', value: reserved },
        ].map((box) => (
          <Card key={box.label}>
            <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
              <CardDescription>{box.label}</CardDescription>
              <Coins className="h-4 w-4 text-blue-400" />
            </CardHeader>
            <CardContent>
              <p className="font-mono text-2xl font-semibold tabular-nums text-white">
                {box.value.toLocaleString()} LP
              </p>
            </CardContent>
          </Card>
        ))}
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Progress Towards 1,000 Lifetime LP</CardTitle>
            <CardDescription>
              {lifetimeEarned.toLocaleString()} / {threshold.toLocaleString()} LP ({progress}%)
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="h-3 w-full overflow-hidden rounded-full bg-slate-800">
              <div
                className="h-full rounded-full bg-gradient-to-r from-blue-500 to-violet-500 transition-all"
                style={{ width: `${progress}%` }}
              />
            </div>
            <div className="flex items-start gap-2.5 rounded-xl border border-slate-800 bg-slate-900/50 p-3 text-xs text-slate-300">
              <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />
              <div className="space-y-1">
                <p className="font-medium text-white">How LendR Points Are Earned</p>
                <ul className="list-disc space-y-1 pl-4 text-slate-400">
                  <li>Only verified completed computational tasks generate LP rewards.</li>
                  <li>Simply keeping a device online without completing tasks earns 0 LP.</li>
                  <li>Failed or cancelled jobs never reward providers and release reserves.</li>
                  <li>Unique idempotency keys guarantee duplicate rewards cannot be issued.</li>
                </ul>
              </div>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Transaction History ({pointsHistory.length})</CardTitle>
            <CardDescription>Immutable ledger entries recorded in PostgreSQL.</CardDescription>
          </CardHeader>
          <CardContent>
            {pointsHistory.length === 0 ? (
              <p className="text-xs text-slate-500">No LP transactions recorded yet.</p>
            ) : (
              <div className="max-h-72 space-y-2 overflow-y-auto pr-1">
                {pointsHistory.map((tx) => (
                  <div
                    key={tx.id}
                    className="flex items-center justify-between rounded-xl border border-slate-800/80 bg-slate-900/40 px-3 py-2 text-xs"
                  >
                    <div>
                      <p className="font-medium text-slate-200">{tx.description}</p>
                      <p className="font-mono text-[11px] text-slate-500">
                        {new Date(tx.created_at).toLocaleString()}
                      </p>
                    </div>
                    <Badge
                      tone={
                        tx.transaction_type === 'reward' || tx.transaction_type === 'release'
                          ? 'success'
                          : 'warning'
                      }
                    >
                      {tx.transaction_type}: {tx.amount} LP
                    </Badge>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

