import { useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ArrowLeft, CheckCircle2, Download, FileText } from 'lucide-react';
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { Alert, Badge, Button, Card, CardHeader, ConfirmDialog, ErrorState, LoadingBlock, Progress, Stat } from '@/components/ui';
import { JobStatusBadge } from '@/components/domain';
import { useApi } from '@/hooks/useApi';
import { endpoints, errorMessage, type JobDetail, type OutputFile } from '@/lib/api';
import { bytes, credits, dateTime, duration, rate, SPEEDS } from '@/lib/format';
import { toast, useSession } from '@/lib/store';
import { cn } from '@/lib/utils';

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
  images: 'Images processed',
  format: 'Output format',
  max_size: 'Longest side (px)',
  spot_checked: 'Spot-checked image',
  duration_seconds: 'Video length (s)',
  codec: 'Codec',
  resolution: 'Resolution',
  segments: 'Segments',
  size_bytes: 'Output size',
  frames: 'Frames rendered',
  verified_frame: 'Verified frame',
  frame_difference: 'Verification pixel difference',
  words: 'Words',
  language: 'Language',
  verification_similarity: 'Verification similarity',
  models_trained: 'Models trained',
  rejected: 'Models rejected',
  rounds: 'Rounds',
  best_round: 'Best round',
  validation_accuracy: 'Validation accuracy (hidden set)',
  validation_rmse: 'Validation RMSE (hidden set)',
};

const PHASE_LABEL: Record<string, string> = {
  main: 'Compute',
  process: 'Process',
  encode: 'Encode segments',
  merge: 'Join',
  render: 'Render frames',
  verify: 'Verification copy',
  tiebreak: 'Tie-break',
  preview: 'Preview',
  transcribe: 'Transcribe',
  train: 'Train models',
  round: 'Training rounds',
};

const CHART = {
  accent: 'rgb(var(--color-accent))',
  grid: 'rgb(var(--color-line))',
  muted: 'rgb(var(--color-muted))',
};

export function JobDetailPage() {
  const { id = '' } = useParams();
  const bump = useSession((s) => s.bump);
  const { data: job, error, loading, reload } = useApi(() => endpoints.job(id), [id]);
  const outputs = useApi(() => endpoints.jobOutputs(id), [id, job?.status]);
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
  const phases = Array.from(new Set(job.tasks.map((t) => t.phase)));
  const speedLabel = SPEEDS[job.speed as keyof typeof SPEEDS]?.label ?? job.speed;

  return (
    <div className="space-y-6">
      <Link to="/jobs" className="inline-flex items-center gap-1.5 text-sm text-muted hover:text-fg"><ArrowLeft className="h-4 w-4" /> My Jobs</Link>
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="min-w-0">
          <p className="text-xs font-medium uppercase tracking-wider text-muted">{job.workload_title}</p>
          <div className="mt-0.5 flex items-center gap-3">
            <h1 className="truncate text-xl font-semibold">{job.title}</h1>
            <JobStatusBadge status={job.status} />
          </div>
          <p className="mt-1 font-mono text-xs text-muted">{job.id}</p>
        </div>
        {active && <Button variant="danger" onClick={() => setConfirm(true)}>Cancel job</Button>}
      </div>

      {job.status === 'pending' && (
        <Alert tone="info">
          Queued: waiting for {job.target_machine_public_id ? <>machine <span className="font-mono">{job.target_machine_public_id}</span></> : 'a matching machine priced at or below ' + rate(job.max_rate)}.
          Your own machines never run your jobs.
        </Alert>
      )}
      {job.status === 'failed' && <Alert tone="error">{job.error_message} · {credits(job.credit_cost)} credits were refunded to your balance.</Alert>}
      {job.status === 'cancelled' && <Alert tone="warning">{job.error_message ?? 'Cancelled.'} {credits(job.credit_cost)} credits were refunded to your balance.</Alert>}

      <Card className="grid grid-cols-2 gap-5 p-5 sm:grid-cols-4">
        <Stat
          label={job.status === 'completed' ? 'Paid' : 'Reserved'}
          value={credits(job.status === 'completed' ? job.credit_spent : job.credit_cost)}
          hint={job.status === 'completed' ? `${credits(job.credit_cost - job.credit_spent)} of ${credits(job.credit_cost)} refunded` : active ? `${speedLabel} · up to ${rate(job.max_rate)}` : 'Refunded'}
        />
        <Stat label="Progress" value={`${job.completed_tasks}/${job.total_tasks}`} hint={active && job.phase ? `Phase: ${PHASE_LABEL[job.phase.split(' ')[0]] ?? job.phase}` : 'tasks verified'} />
        <Stat label="Duration" value={duration(job.duration_seconds)} hint={job.started_at ? `Started ${dateTime(job.started_at)}` : 'Not started'} />
        <Stat label="Machines" value={job.assigned_machines.length || '—'} hint={job.assigned_machines.join(', ') || undefined} />
      </Card>
      <div>
        <Progress value={(job.completed_tasks / Math.max(1, job.total_tasks)) * 100} tone={job.status === 'completed' ? 'success' : 'accent'} />
        {phases.length > 1 && (
          <div className="mt-3 flex flex-wrap items-center gap-2 text-xs">
            {phases.map((p, i) => {
              const tasks = job.tasks.filter((t) => t.phase === p);
              const done = tasks.every((t) => t.status === 'completed');
              const running = tasks.some((t) => t.status === 'running' || t.status === 'assigned');
              return (
                <span key={p} className="flex items-center gap-2">
                  {i > 0 && <span className="h-px w-4 bg-line" />}
                  <span className={cn('rounded-full border px-2.5 py-0.5', done ? 'border-success/40 text-success' : running ? 'border-accent/50 text-accent' : 'border-line text-muted')}>
                    {PHASE_LABEL[p] ?? p} · {tasks.filter((t) => t.status === 'completed').length}/{tasks.length}
                  </span>
                </span>
              );
            })}
          </div>
        )}
      </div>

      {job.status === 'completed' && <ResultPanel job={job} outputs={outputs.data ?? []} />}

      <Card>
        <CardHeader title="Tasks" description="Each task runs on one machine. Its price is fixed when it is assigned: units × market rate × that machine's multiplier." />
        <div className="overflow-x-auto">
          <table className="w-full">
            <thead className="border-b border-line">
              <tr>
                <th className="th">#</th><th className="th">Phase</th><th className="th">Status</th><th className="th">Machine</th>
                <th className="th text-right">Units</th><th className="th text-right">Price</th><th className="th text-right">Run time</th><th className="th">Note</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {job.tasks.map((t) => (
                <tr key={t.id}>
                  <td className="td tabular-nums text-muted">{t.task_index + 1}</td>
                  <td className="td text-xs text-muted">{PHASE_LABEL[t.phase] ?? t.phase}</td>
                  <td className="td"><Badge tone={t.status === 'completed' ? 'success' : t.status === 'failed' ? 'danger' : t.status === 'running' || t.status === 'assigned' ? 'accent' : t.status === 'cancelled' ? 'warning' : 'neutral'}>{t.status === 'pending' ? 'queued' : t.status}</Badge></td>
                  <td className="td font-mono text-xs text-muted">{t.machine_public_id ?? '—'}</td>
                  <td className="td text-right tabular-nums text-muted">{t.units}</td>
                  <td className="td text-right tabular-nums">{t.status === 'pending' ? '—' : credits(t.price)}</td>
                  <td className="td text-right tabular-nums text-muted">{t.output_data?.duration_ms != null ? duration(Number(t.output_data.duration_ms) / 1000) : '—'}</td>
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

function ResultPanel({ job, outputs }: { job: JobDetail; outputs: OutputFile[] }) {
  const result = (job.result_data ?? {}) as Record<string, unknown>;
  const files = outputs.filter((o) => o.kind === 'result');
  const previews = outputs.filter((o) => o.kind === 'preview');
  const video = files.find((f) => f.content_type.startsWith('video/'));
  const facts = Object.entries(result).filter(([k, v]) => k in RESULT_LABELS && (typeof v !== 'object' || v === null));
  const validation = (result.final_validation ?? result.best_validation) as Record<string, number> | undefined;
  if (validation) {
    if (validation.accuracy != null) facts.unshift(['validation_accuracy', `${(validation.accuracy * 100).toFixed(1)}%`]);
    if (validation.rmse != null) facts.unshift(['validation_rmse', validation.rmse.toFixed(4)]);
  }

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader title={<span className="inline-flex items-center gap-2"><CheckCircle2 className="h-4 w-4 text-success" /> Result (verified)</span>} />
        <div className="grid gap-0 lg:grid-cols-2">
          <dl className="divide-y divide-line border-line lg:border-r">
            {facts.map(([k, v]) => (
              <div key={k} className="flex flex-col gap-1 px-5 py-3 text-sm sm:flex-row sm:justify-between">
                <dt className="text-muted">{RESULT_LABELS[k]}</dt>
                <dd className="break-all font-mono text-fg sm:text-right">{k === 'size_bytes' ? bytes(Number(v)) : typeof v === 'number' ? v.toLocaleString() : String(v)}</dd>
              </div>
            ))}
          </dl>
          <div className="space-y-2 p-5">
            <p className="label">Downloads</p>
            {files.length === 0 && <p className="text-sm text-muted">This job's result is the data on the left.</p>}
            {files.map((f) => (
              <a key={f.id} href={f.url} className="flex items-center gap-3 rounded-md border border-line bg-bg px-3 py-2.5 text-sm hover:border-accent/50" download={f.filename}>
                <FileText className="h-4 w-4 shrink-0 text-muted" />
                <span className="min-w-0 flex-1 truncate text-fg">{f.filename}</span>
                <span className="text-xs text-muted">{bytes(f.size_bytes)}</span>
                <Download className="h-4 w-4 text-accent" />
              </a>
            ))}
            {files.length > 0 && <p className="pt-1 text-xs text-muted">Links are valid for one hour; reload the page for fresh ones.</p>}
          </div>
        </div>
      </Card>

      {video && (
        <Card className="overflow-hidden">
          <video src={video.url} controls className="max-h-[480px] w-full bg-black" poster={previews[0]?.url} />
        </Card>
      )}
      {previews.length > 0 && !video && (
        <Card>
          <CardHeader title="Preview" />
          <div className="grid grid-cols-2 gap-2 p-4 sm:grid-cols-4">
            {previews.map((p) => (
              <a key={p.id} href={p.url} target="_blank" rel="noreferrer" className="group overflow-hidden rounded-md border border-line bg-bg">
                <img src={p.url} alt={p.filename} className="aspect-video w-full object-cover transition-transform group-hover:scale-[1.02]" loading="lazy" />
              </a>
            ))}
          </div>
        </Card>
      )}
      {typeof result.preview === 'string' && (
        <Card>
          <CardHeader title="Transcript preview" />
          <p className="whitespace-pre-wrap p-5 text-sm leading-relaxed text-fg/90">{result.preview}…</p>
        </Card>
      )}
      {Array.isArray(result.leaderboard) && <Leaderboard result={result} />}
      {Array.isArray(result.history) && <TrainingHistory result={result} />}
    </div>
  );
}

type Board = { config: { lr: number; hidden: number }; status: string; reason?: string; validation?: Record<string, number>; train_loss?: number; history?: number[] }[];

function Leaderboard({ result }: { result: Record<string, unknown> }) {
  const board = result.leaderboard as Board;
  const metric = String(result.metric);
  const best = board.find((b) => b.status === 'verified');
  const curve = (best?.history ?? []).map((loss, i) => ({ step: i + 1, loss }));
  return (
    <Card>
      <CardHeader title="Leaderboard" description={`Scored on a validation set no lender saw. Metric: ${metric === 'accuracy' ? 'accuracy (higher is better)' : 'RMSE (lower is better)'}.`} />
      <div className="overflow-x-auto">
        <table className="w-full">
          <thead className="border-b border-line">
            <tr><th className="th">#</th><th className="th">Learning rate</th><th className="th">Hidden units</th><th className="th text-right">{metric === 'accuracy' ? 'Accuracy' : 'RMSE'}</th><th className="th text-right">Validation loss</th><th className="th text-right">Train loss</th><th className="th">Status</th></tr>
          </thead>
          <tbody className="divide-y divide-line">
            {board.map((b, i) => (
              <tr key={i} className={i === 0 && b.status === 'verified' ? 'bg-accent/5' : ''}>
                <td className="td tabular-nums text-muted">{i + 1}</td>
                <td className="td font-mono text-sm">{b.config.lr}</td>
                <td className="td font-mono text-sm">{b.config.hidden === 0 ? 'linear' : b.config.hidden}</td>
                <td className="td text-right tabular-nums">{b.validation ? (metric === 'accuracy' ? `${(b.validation.accuracy * 100).toFixed(1)}%` : b.validation.rmse.toFixed(4)) : '—'}</td>
                <td className="td text-right tabular-nums text-muted">{b.validation?.loss.toFixed(4) ?? '—'}</td>
                <td className="td text-right tabular-nums text-muted">{b.train_loss?.toFixed(4) ?? '—'}</td>
                <td className="td">{b.status === 'verified' ? <Badge tone="success">{i === 0 ? 'Best' : 'Verified'}</Badge> : <Badge tone="danger" className="max-w-[12rem] truncate">{b.reason ?? 'Rejected'}</Badge>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {curve.length > 1 && (
        <div className="h-56 border-t border-line p-4">
          <p className="mb-2 text-xs text-muted">Training loss of the best model</p>
          <ResponsiveContainer width="100%" height="85%">
            <LineChart data={curve}>
              <CartesianGrid stroke={CHART.grid} strokeDasharray="3 3" />
              <XAxis dataKey="step" stroke={CHART.muted} fontSize={11} tickLine={false} />
              <YAxis stroke={CHART.muted} fontSize={11} tickLine={false} width={44} />
              <Tooltip contentStyle={{ background: 'rgb(var(--color-card))', border: '1px solid rgb(var(--color-line))', fontSize: 12 }} />
              <Line type="monotone" dataKey="loss" stroke={CHART.accent} strokeWidth={2} dot={false} />
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}
    </Card>
  );
}

function TrainingHistory({ result }: { result: Record<string, unknown> }) {
  const metric = String(result.metric);
  const history = result.history as { round: number; validation: Record<string, number>; accepted: number; rejected: number }[];
  const data = history.map((h) => ({ round: h.round, value: metric === 'accuracy' ? h.validation.accuracy * 100 : h.validation.rmse, loss: h.validation.loss }));
  const rejected = history.reduce((n, h) => n + h.rejected, 0);
  return (
    <Card>
      <CardHeader
        title="Training rounds"
        description={`${history.length} rounds. Each round averaged the accepted updates; ${rejected} update${rejected === 1 ? ' was' : 's were'} rejected as outliers.`}
      />
      <div className="h-64 p-4">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={data}>
            <CartesianGrid stroke={CHART.grid} strokeDasharray="3 3" />
            <XAxis dataKey="round" stroke={CHART.muted} fontSize={11} tickLine={false} />
            <YAxis stroke={CHART.muted} fontSize={11} tickLine={false} width={44} />
            <Tooltip
              contentStyle={{ background: 'rgb(var(--color-card))', border: '1px solid rgb(var(--color-line))', fontSize: 12 }}
              formatter={(v: number) => (metric === 'accuracy' ? `${v.toFixed(1)}%` : v.toFixed(4))}
            />
            <Line type="monotone" dataKey="value" name={metric === 'accuracy' ? 'Validation accuracy' : 'Validation RMSE'} stroke={CHART.accent} strokeWidth={2} dot={false} />
          </LineChart>
        </ResponsiveContainer>
      </div>
    </Card>
  );
}
