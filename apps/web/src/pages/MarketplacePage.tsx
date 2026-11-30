import { useState } from 'react';
import { CheckCircle2, Cpu, Play, Shield } from 'lucide-react';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { createJob, type MarketplaceWorkload } from '@/lib/api';
import { useAppStore } from '@/store/useAppStore';

export function MarketplacePage() {
  const { workloads, dashboard, refreshAll, setActiveSection } = useAppStore();
  const [busyType, setBusyType] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  const handleLaunch = async (w: MarketplaceWorkload, mode: 'platform_earn' | 'peer_borrow') => {
    setBusyType(w.workload_type);
    setMessage(null);
    try {
      const job = await createJob({
        workload_type: w.workload_type,
        execution_mode: mode,
        input_params: w.default_params,
      });
      await refreshAll();
      setMessage(`Submitted ${w.title} (Job ${job.id.slice(0, 8)})`);
    } catch (err: unknown) {
      const detail =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        'Submission failed.';
      setMessage(detail);
    } finally {
      setBusyType(null);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-white">Marketplace</h1>
          <p className="text-sm text-slate-400">
            Predefined, mathematically verifiable workloads safe for trusted compute pools.
          </p>
        </div>
        <Button variant="secondary" size="sm" onClick={() => setActiveSection('jobs')}>
          View Job Queue
        </Button>
      </div>

      {message && (
        <div className="rounded-xl border border-blue-500/30 bg-blue-500/10 px-4 py-2.5 text-xs text-blue-200">
          {message}
        </div>
      )}

      <div className="grid gap-4 lg:grid-cols-3">
        {workloads.map((w) => (
          <Card key={w.workload_type} className="flex flex-col justify-between">
            <CardHeader>
              <div className="mb-2 flex items-center justify-between">
                <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-blue-500/15 text-blue-400">
                  <Cpu className="h-4 w-4" />
                </div>
                <Badge tone="accent">+{w.demo_lp_reward_per_task} LP / task</Badge>
              </div>
              <CardTitle className="text-base">{w.title}</CardTitle>
              <CardDescription className="leading-relaxed">{w.description}</CardDescription>
            </CardHeader>

            <CardContent className="space-y-4">
              <div className="space-y-1.5 rounded-xl border border-slate-800/80 bg-slate-900/50 p-3 text-xs">
                <div className="flex items-center justify-between text-slate-400">
                  <span>Peer Borrow Est. Cost</span>
                  <span className="font-mono font-semibold text-slate-200">
                    {w.estimated_lp_cost} LP
                  </span>
                </div>
                <div className="flex items-center gap-1.5 text-emerald-300">
                  <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
                  <span>{w.verification_method}</span>
                </div>
              </div>

              <div className="flex flex-col gap-2">
                <Button
                  size="sm"
                  disabled={busyType === w.workload_type}
                  onClick={() => void handleLaunch(w, 'platform_earn')}
                >
                  <Play className="h-3.5 w-3.5" />
                  <span>Run Platform Workload (Earn LP)</span>
                </Button>
                <Button
                  size="sm"
                  variant="secondary"
                  disabled={!dashboard?.borrow_unlocked || busyType === w.workload_type}
                  onClick={() => void handleLaunch(w, 'peer_borrow')}
                >
                  <Shield className="h-3.5 w-3.5" />
                  <span>
                    {dashboard?.borrow_unlocked
                      ? `Peer Borrow (${w.estimated_lp_cost} LP)`
                      : 'Peer Borrow (Unlocks at 1,000 LP)'}
                  </span>
                </Button>
              </div>
            </CardContent>
          </Card>
        ))}
      </div>
    </div>
  );
}

