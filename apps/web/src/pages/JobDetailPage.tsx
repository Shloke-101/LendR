import { useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ArrowLeft, CheckCircle2 } from 'lucide-react';
import { Alert, Badge, Button, Card, CardHeader, ConfirmDialog, ErrorState, LoadingBlock, Progress, Stat } from '@/components/ui';
import { JobStatusBadge } from '@/components/domain';
import { useApi } from '@/hooks/useApi';
import { endpoints, errorMessage } from '@/lib/api';
import { credits, dateTime, duration } from '@/lib/format';
import { toast, useSession } from '@/lib/store';

const RESULT_LABELS: Record<string, string> = {
  total_sum: 'Sum of squares',
  start: 'Range start',
  end: 'Range end',
  total_iterations: 'Hash iterations',
  combined_digest: 'Combined digest',
  aggregate_ops_per_sec: 'Throughput (hashes/s)',
  total_elements: 'Elements processed',
  total_norm_sq: 'Squared L2 norm',
  total_worker_duration_ms: 'Total worker time (ms)',
};

export function JobDetailPage() {
  const { id = '' } = useParams();
  const bump = useSession((s) => s.bump);
  const { data: job, error, loading, reload } = useApi(() => endpoints.job(id), [id]);
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);

  if (loading) return <LoadingBlock />;
  if (error || !job) return <Card><ErrorState message={error ?? 'Job not found.'} onRetry={reload} /></Card>;

  const cancel = async () => {
    setBusy(true);
    try {
      await endpoints.cancelJob(job.id);
      toast.success(`Job cancelled. ${credits(job.credit_cost)} credits refunded.`);
      bump();
      void reload();
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(false);
      setConfirm(false);
    }
  };

  const active = job.status === 'pending' || job.status === 'running';
  const result = job.result_data ?? {};

  return (
    <div className="space-y-6">
      <Link to="/jobs" className="inline-flex items-center gap-1.5 text-sm text-muted hover:text-fg"><ArrowLeft className="h-4 w-4" /> My Jobs</Link>
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <div className="flex items-center gap-3">
            <h1 className="text-xl font-semibold">{job.workload_title}</h1>
            <JobStatusBadge status={job.status} />
          </div>
          <p className="mt-1 font-mono text-xs text-muted">{job.id}</p>
        </div>
        {active && <Button variant="danger" onClick={() => setConfirm(true)}>Cancel job</Button>}
      </div>

      {job.status === 'pending' && (
        <Alert tone="info">
          Queued: waiting for {job.target_machine_public_id ? <>machine <span className="font-mono">{job.target_machine_public_id}</span></> : 'an available peer machine'}.
          Your own machines never run your borrowed jobs.
        </Alert>
      )}
      {job.status === 'failed' && <Alert tone="error">{job.error_message} · {credits(job.credit_cost)} credits were refunded to your balance.</Alert>}
      {job.status === 'cancelled' && <Alert tone="warning">{job.error_message ?? 'Cancelled.'} {credits(job.credit_cost)} credits were refunded to your balance.</Alert>}

      <Card className="grid grid-cols-2 gap-5 p-5 sm:grid-cols-4">
        <Stat label="Cost" value={`${credits(job.credit_cost)}`} hint={job.status === 'completed' ? 'Paid to lenders' : active ? 'Reserved' : 'Refunded'} />
        <Stat label="Progress" value={`${job.completed_tasks}/${job.total_tasks}`} hint="tasks verified" />
        <Stat label="Duration" value={duration(job.duration_seconds)} hint={job.started_at ? `Started ${dateTime(job.started_at)}` : 'Not started'} />
        <Stat label="Machines" value={job.assigned_machines.length || '—'} hint={job.assigned_machines.join(', ') || undefined} />
      </Card>
      <Progress value={(job.completed_tasks / job.total_tasks) * 100} tone={job.status === 'completed' ? 'success' : 'accent'} />

      {job.status === 'completed' && (
        <Card>
          <CardHeader title={<span className="inline-flex items-center gap-2"><CheckCircle2 className="h-4 w-4 text-success" /> Result (verified)</span>} />
          <dl className="divide-y divide-line">
            {Object.entries(result)
              .filter(([k]) => k in RESULT_LABELS)
              .map(([k, v]) => (
                <div key={k} className="flex flex-col gap-1 px-5 py-3 text-sm sm:flex-row sm:justify-between">
                  <dt className="text-muted">{RESULT_LABELS[k]}</dt>
                  <dd className="break-all font-mono text-fg sm:text-right">{typeof v === 'number' ? v.toLocaleString() : String(v)}</dd>
                </div>
              ))}
          </dl>
        </Card>
      )}

      <Card>
        <CardHeader title="Tasks" description={`Input: ${Object.entries(job.input_params).map(([k, v]) => `${k}=${v.toLocaleString()}`).join(', ')}`} />
        <div className="overflow-x-auto">
          <table className="w-full">
            <thead className="border-b border-line">
              <tr><th className="th">#</th><th className="th">Status</th><th className="th">Machine</th><th className="th text-right">Run time</th><th className="th text-right">Retries</th><th className="th">Note</th></tr>
            </thead>
            <tbody className="divide-y divide-line">
              {job.tasks.map((t) => (
                <tr key={t.id}>
                  <td className="td tabular-nums text-muted">{t.task_index + 1}</td>
                  <td className="td"><Badge tone={t.status === 'completed' ? 'success' : t.status === 'failed' ? 'danger' : t.status === 'running' || t.status === 'assigned' ? 'accent' : t.status === 'cancelled' ? 'warning' : 'neutral'}>{t.status === 'pending' ? 'queued' : t.status}</Badge></td>
                  <td className="td font-mono text-xs text-muted">{t.machine_public_id ?? '—'}</td>
                  <td className="td text-right tabular-nums text-muted">{t.output_data?.duration_ms != null ? `${Math.round(Number(t.output_data.duration_ms))} ms` : '—'}</td>
                  <td className="td text-right tabular-nums text-muted">{t.retry_count}</td>
                  <td className="td max-w-xs truncate text-xs text-muted" title={t.error_message ?? ''}>{t.error_message ?? ''}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      <ConfirmDialog
        open={confirm}
        title="Cancel this job?"
        message={`Unfinished tasks are stopped and the ${credits(job.credit_cost)} reserved credits are refunded to your available balance.`}
        confirmLabel="Cancel job"
        danger
        loading={busy}
        onConfirm={cancel}
        onClose={() => setConfirm(false)}
      />
    </div>
  );
}
