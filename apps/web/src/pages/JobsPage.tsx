import { useState, type FormEvent } from 'react';
import { Ban, ChevronDown, ChevronUp, Play } from 'lucide-react';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { cancelJob, createJob, fetchJobDetail, type JobItem } from '@/lib/api';
import { useAppStore } from '@/store/useAppStore';

function formatDuration(job: JobItem): string {
  if (!job.completed_at) return job.status === 'running' ? 'Running...' : '—';
  const ms = new Date(job.completed_at).getTime() - new Date(job.created_at).getTime();
  return `${Math.max(0, ms / 1000).toFixed(2)}s`;
}

const LP_COST_PER_CHUNK: Record<string, number> = {
  parallel_sum_squares: 10,
  cpu_benchmark: 8,
  batch_numerical: 9,
};

export function JobsPage() {
  const { jobs, dashboard, networkNodes, user, refreshAll } = useAppStore();
  const [workloadType, setWorkloadType] = useState<
    'parallel_sum_squares' | 'cpu_benchmark' | 'batch_numerical'
  >('parallel_sum_squares');
  const [executionMode, setExecutionMode] = useState<
    'platform_earn' | 'demo_borrow' | 'peer_borrow'
  >('platform_earn');
  const [start, setStart] = useState(1);
  const [end, setEnd] = useState(200000);
  const [chunks, setChunks] = useState(4);
  const [iterations, setIterations] = useState(200000);
  const [vectorSize, setVectorSize] = useState(100000);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [expandedJob, setExpandedJob] = useState<JobItem | null>(null);

  const effectiveChunks =
    workloadType === 'parallel_sum_squares'
      ? Math.max(1, Math.min(chunks, Math.max(1, end - start + 1)))
      : Math.max(1, chunks);
  const peerCost = (LP_COST_PER_CHUNK[workloadType] ?? 10) * effectiveChunks;
  const rewardRate = dashboard?.demo_reward_rate_per_task ?? 10;
  const spendable = dashboard?.spendable_balance ?? 0;
  const peerNodesOnline = networkNodes.filter(
    (n) =>
      n.user_id !== user?.id &&
      n.is_lending &&
      (n.status === 'online' || n.status === 'busy'),
  ).length;

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const input_params: Record<string, number> =
        workloadType === 'parallel_sum_squares'
          ? { start, end, chunks }
          : workloadType === 'cpu_benchmark'
            ? { iterations, chunks }
            : { vector_size: vectorSize, chunks, seed: 42 };
      await createJob({ workload_type: workloadType, execution_mode: executionMode, input_params });
      await refreshAll();
    } catch (err: unknown) {
      const detail =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        'Failed to submit job.';
      setError(detail);
    } finally {
      setSubmitting(false);
    }
  };

  const handleExpand = async (jobId: string) => {
    if (expandedJob?.id === jobId) {
      setExpandedJob(null);
      return;
    }
    const detail = await fetchJobDetail(jobId);
    setExpandedJob(detail);
  };

  const handleCancel = async (jobId: string) => {
    await cancelJob(jobId);
    await refreshAll();
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-white">Jobs</h1>
        <p className="text-sm text-slate-400">
          Submit verifiable distributed workloads and monitor task chunk execution.
        </p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Submit Computational Job</CardTitle>
          <CardDescription>
            Jobs split deterministically across connected workers and verify outputs before
            crediting LP.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleSubmit} className="grid gap-4 md:grid-cols-4">
            <div className="space-y-1.5">
              <label className="text-xs font-medium text-slate-300">Workload</label>
              <select
                value={workloadType}
                onChange={(e) =>
                  setWorkloadType(
                    e.target.value as
                      | 'parallel_sum_squares'
                      | 'cpu_benchmark'
                      | 'batch_numerical',
                  )
                }
                className="h-10 w-full rounded-xl border border-slate-800 bg-slate-950/70 px-3 text-sm text-slate-100"
              >
                <option value="parallel_sum_squares">Parallel Sum of Squares</option>
                <option value="cpu_benchmark">CPU Benchmark</option>
                <option value="batch_numerical">Batch Numerical Norm</option>
              </select>
            </div>

            <div className="space-y-1.5">
              <label className="text-xs font-medium text-slate-300">Execution Mode</label>
              <select
                value={executionMode}
                onChange={(e) =>
                  setExecutionMode(
                    e.target.value as 'platform_earn' | 'demo_borrow' | 'peer_borrow',
                  )
                }
                className="h-10 w-full rounded-xl border border-slate-800 bg-slate-950/70 px-3 text-sm text-slate-100"
              >
                <option value="platform_earn">Platform Workload (Earn LP)</option>
                <option value="demo_borrow">Controlled Demo Borrow</option>
                <option value="peer_borrow" disabled={!dashboard?.borrow_unlocked}>
                  Peer Borrow {dashboard?.borrow_unlocked ? '(Unlocked)' : '(Needs 1,000 LP)'}
                </option>
              </select>
            </div>

            {workloadType === 'parallel_sum_squares' ? (
              <>
                <div className="space-y-1.5">
                  <label className="text-xs font-medium text-slate-300">Range Start / End</label>
                  <div className="flex gap-2">
                    <input
                      type="number"
                      min={0}
                      value={start}
                      onChange={(e) => setStart(Number(e.target.value))}
                      className="h-10 w-full rounded-xl border border-slate-800 bg-slate-950/70 px-3 text-sm text-slate-100"
                    />
                    <input
                      type="number"
                      min={1}
                      value={end}
                      onChange={(e) => setEnd(Number(e.target.value))}
                      className="h-10 w-full rounded-xl border border-slate-800 bg-slate-950/70 px-3 text-sm text-slate-100"
                    />
                  </div>
                </div>
              </>
            ) : workloadType === 'cpu_benchmark' ? (
              <div className="space-y-1.5">
                <label className="text-xs font-medium text-slate-300">Iterations</label>
                <input
                  type="number"
                  min={1000}
                  max={5000000}
                  value={iterations}
                  onChange={(e) => setIterations(Number(e.target.value))}
                  className="h-10 w-full rounded-xl border border-slate-800 bg-slate-950/70 px-3 text-sm text-slate-100"
                />
              </div>
            ) : (
              <div className="space-y-1.5">
                <label className="text-xs font-medium text-slate-300">Vector Size</label>
                <input
                  type="number"
                  min={100}
                  max={2000000}
                  value={vectorSize}
                  onChange={(e) => setVectorSize(Number(e.target.value))}
                  className="h-10 w-full rounded-xl border border-slate-800 bg-slate-950/70 px-3 text-sm text-slate-100"
                />
              </div>
            )}

            <div className="flex items-end gap-2">
              <div className="w-24 space-y-1.5">
                <label className="text-xs font-medium text-slate-300">Chunks</label>
                <input
                  type="number"
                  min={1}
                  max={64}
                  value={chunks}
                  onChange={(e) => setChunks(Number(e.target.value))}
                  className="h-10 w-full rounded-xl border border-slate-800 bg-slate-950/70 px-3 text-sm text-slate-100"
                />
              </div>
              <Button type="submit" className="flex-1" disabled={submitting}>
                <Play className="h-4 w-4" />
                <span>{submitting ? 'Submitting...' : 'Run Job'}</span>
              </Button>
            </div>
          </form>

          <div className="mt-3 rounded-xl border border-slate-800 bg-slate-950/50 px-3 py-2 text-xs text-slate-300">
            {executionMode === 'peer_borrow' ? (
              <>
                Costs <strong className="text-white">{peerCost} LP</strong> (spendable:{' '}
                {spendable.toLocaleString()} LP). The LP is reserved now, paid to the lenders
                whose machines run the chunks once the result is verified, and refunded if the
                job fails or is cancelled. Runs only on other users&apos; machines
                {' '}({peerNodesOnline} peer node{peerNodesOnline === 1 ? '' : 's'} lending now).
              </>
            ) : executionMode === 'demo_borrow' ? (
              <>
                Free trial of borrowing: no LP is charged to you. Lenders are paid{' '}
                {rewardRate} LP per verified chunk by the platform.
              </>
            ) : (
              <>
                Free platform workload. Each verified chunk pays the owner of the machine that
                ran it {rewardRate} LP, so this is how lenders bootstrap toward the{' '}
                {(dashboard?.borrow_unlock_threshold ?? 1000).toLocaleString()} LP borrowing
                unlock.
              </>
            )}
          </div>

          {error && (
            <div className="mt-3 rounded-xl border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
              {error}
            </div>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Submitted Jobs ({jobs.length})</CardTitle>
          <CardDescription>Click a job to inspect distributed task chunks.</CardDescription>
        </CardHeader>
        <CardContent>
          {jobs.length === 0 ? (
            <p className="text-xs text-slate-500">No jobs submitted yet.</p>
          ) : (
            <div className="space-y-3">
              {jobs.map((job) => {
                const pct =
                  job.total_tasks > 0
                    ? Math.round((job.completed_tasks / job.total_tasks) * 100)
                    : 0;
                const tone =
                  job.status === 'completed'
                    ? 'success'
                    : job.status === 'failed'
                      ? 'danger'
                      : job.status === 'running'
                        ? 'accent'
                        : 'default';

                return (
                  <div
                    key={job.id}
                    className="rounded-xl border border-slate-800/80 bg-slate-900/40 p-4 text-xs"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-3">
                      <div className="space-y-1">
                        <div className="flex items-center gap-2">
                          <span className="font-mono text-slate-300">
                            {job.id.slice(0, 8)}
                          </span>
                          <span className="font-semibold text-white">{job.workload_type}</span>
                          <Badge tone={tone}>{job.status}</Badge>
                          <Badge tone="default">{job.execution_mode}</Badge>
                        </div>
                        <p className="text-slate-400">
                          Devices:{' '}
                          {job.assigned_devices.length > 0
                            ? job.assigned_devices.join(', ')
                            : 'Queued'}{' '}
                          · Duration: {formatDuration(job)}
                          {job.execution_mode === 'peer_borrow' && ` · Cost: ${job.lp_cost} LP`}
                        </p>
                        {job.status === 'pending' && (
                          <p className="text-amber-300/80">
                            {job.execution_mode === 'peer_borrow'
                              ? "Waiting for another user's node to start lending."
                              : 'Waiting for a lending node that is within its CPU/RAM limits.'}
                          </p>
                        )}
                      </div>

                      <div className="flex items-center gap-2">
                        <span className="font-mono tabular-nums text-slate-300">
                          {job.completed_tasks}/{job.total_tasks} ({pct}%)
                        </span>
                        {(job.status === 'pending' || job.status === 'running') && (
                          <Button
                            size="sm"
                            variant="secondary"
                            onClick={() => void handleCancel(job.id)}
                          >
                            <Ban className="h-3.5 w-3.5" /> Cancel
                          </Button>
                        )}
                        <Button
                          size="sm"
                          variant="ghost"
                          onClick={() => void handleExpand(job.id)}
                        >
                          {expandedJob?.id === job.id ? (
                            <ChevronUp className="h-4 w-4" />
                          ) : (
                            <ChevronDown className="h-4 w-4" />
                          )}
                        </Button>
                      </div>
                    </div>

                    <div className="mt-3 h-1.5 w-full overflow-hidden rounded-full bg-slate-800">
                      <div
                        className="h-full rounded-full bg-gradient-to-r from-blue-500 to-violet-500 transition-all"
                        style={{ width: `${pct}%` }}
                      />
                    </div>

                    {job.result_data && (
                      <div className="mt-3 rounded-lg border border-emerald-500/20 bg-emerald-500/5 px-3 py-2 font-mono text-[11px] text-emerald-300">
                        Verified Result: {JSON.stringify(job.result_data)}
                      </div>
                    )}

                    {job.error_message && (
                      <div className="mt-3 rounded-lg border border-rose-500/20 bg-rose-500/5 px-3 py-2 text-[11px] text-rose-300">
                        {job.error_message}
                      </div>
                    )}

                    {expandedJob?.id === job.id && expandedJob.tasks && (
                      <div className="mt-3 space-y-1.5 border-t border-slate-800 pt-3">
                        {expandedJob.tasks.map((task) => (
                          <div
                            key={task.id}
                            className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-slate-950/60 px-3 py-1.5 font-mono text-[11px] text-slate-300"
                          >
                            <span>
                              Chunk #{task.task_index + 1} · {JSON.stringify(task.input_data)}
                            </span>
                            <span>
                              {task.status} (retries: {task.retry_count})
                              {task.error_message && task.status !== 'completed' && (
                                <span className="ml-2 text-amber-300">{task.error_message}</span>
                              )}
                            </span>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
