import { useMemo, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { CheckCircle2, Lock } from 'lucide-react';
import { Alert, Badge, Button, CopyBlock, Field, Progress } from '@/components/ui';
import { endpoints, errorMessage, type CreditSummary, type JobStatus, type Machine, type TxType, type Workload, type WorkloadType } from '@/lib/api';
import { credits } from '@/lib/format';
import { toast, useSession } from '@/lib/store';
import { cn } from '@/lib/utils';

// ------------------------------------------------------------------ machine status
export function MachineBadges({ machine }: { machine: Pick<Machine, 'connected' | 'status' | 'is_sharing' | 'ever_connected'> }) {
  if (!machine.ever_connected) return <Badge tone="warning" dot>Waiting for worker</Badge>;
  return (
    <div className="flex flex-wrap gap-1.5">
      {machine.connected ? <Badge tone="success" dot>Online</Badge> : <Badge dot>Offline</Badge>}
      {machine.connected && machine.status === 'busy' && <Badge tone="warning">Busy</Badge>}
      {machine.is_sharing ? <Badge tone="accent">Sharing</Badge> : <Badge>Not sharing</Badge>}
    </div>
  );
}

export function ResourceBar({ label, used, detail }: { label: string; used: number; detail: string }) {
  const tone = used > 85 ? 'warning' : 'accent';
  return (
    <div>
      <div className="mb-1 flex justify-between text-xs">
        <span className="text-muted">{label}</span>
        <span className="tabular-nums text-fg">{detail}</span>
      </div>
      <Progress value={used} tone={tone} className="h-1.5" />
    </div>
  );
}

// ------------------------------------------------------------------ job / tx status
const JOB_TONE: Record<JobStatus, 'neutral' | 'accent' | 'success' | 'danger' | 'warning'> = {
  pending: 'neutral',
  running: 'accent',
  completed: 'success',
  failed: 'danger',
  cancelled: 'warning',
};
const JOB_LABEL: Record<JobStatus, string> = {
  pending: 'Queued',
  running: 'Running',
  completed: 'Completed',
  failed: 'Failed',
  cancelled: 'Cancelled',
};
export function JobStatusBadge({ status }: { status: JobStatus }) {
  return <Badge tone={JOB_TONE[status]} dot={status === 'running'}>{JOB_LABEL[status]}</Badge>;
}

const TX_META: Record<TxType, { label: string; tone: 'success' | 'accent' | 'warning' | 'neutral' }> = {
  earn: { label: 'Earned', tone: 'success' },
  reserve: { label: 'Reserved', tone: 'warning' },
  spend: { label: 'Spent', tone: 'neutral' },
  refund: { label: 'Refunded', tone: 'accent' },
};
export function TxTypeBadge({ type }: { type: TxType }) {
  return <Badge tone={TX_META[type].tone}>{TX_META[type].label}</Badge>;
}

// ------------------------------------------------------------------ contribution journey
export function ContributionJourney({ summary, compact }: { summary: CreditSummary; compact?: boolean }) {
  const pct = summary.progress_percent;
  if (summary.borrow_unlocked) {
    return (
      <div className="flex items-start gap-3">
        <div className="rounded-md border border-success/30 bg-success/10 p-2">
          <CheckCircle2 className="h-4 w-4 text-success" />
        </div>
        <div>
          <p className="text-sm font-semibold text-fg">Borrowing unlocked</p>
          <p className="mt-0.5 text-sm text-muted">
            You earned {credits(summary.unlock_threshold)} credits by contributing compute. Borrowing stays unlocked
            even when you spend your credits.
          </p>
        </div>
      </div>
    );
  }
  return (
    <div>
      <div className="flex items-baseline justify-between gap-3">
        <p className="text-sm font-semibold text-fg">Your contribution journey</p>
        <p className="text-sm tabular-nums text-muted">
          <span className="font-semibold text-fg">{credits(summary.lifetime_earned)}</span> / {credits(summary.unlock_threshold)} credits
        </p>
      </div>
      <Progress value={pct} className="mt-3" />
      <div className="mt-2 flex justify-between text-xs text-muted">
        <span>{pct.toFixed(0)}% complete</span>
        <span>{credits(summary.remaining_to_unlock)} credits remaining</span>
      </div>
      {!compact && (
        <p className="mt-3 text-sm text-muted">
          Contribute your unused computing power to unlock the ability to borrow resources from the LendR network.
          Each verified task your machine completes earns {credits(summary.platform_reward_per_task)} credits.
        </p>
      )}
    </div>
  );
}

export function BorrowLocked({ summary }: { summary: CreditSummary | null }) {
  return (
    <div className="flex flex-col items-center px-6 py-8 text-center">
      <div className="mb-3 rounded-lg border border-line bg-panel p-2.5">
        <Lock className="h-5 w-5 text-muted" />
      </div>
      <p className="text-sm font-medium">Borrowing is locked</p>
      <p className="mt-1 max-w-md text-sm text-muted">
        Earn {credits(summary?.unlock_threshold ?? 1000)} credits by sharing your machine to unlock borrowing.
        {summary && ` You have earned ${credits(summary.lifetime_earned)} so far.`}
      </p>
      {summary && <Progress value={summary.progress_percent} className="mt-4 max-w-xs" />}
      <Link to="/machines" className="mt-4">
        <Button variant="secondary" size="sm">Share a machine</Button>
      </Link>
    </div>
  );
}

// ------------------------------------------------------------------ submit job
const PARAM_FIELDS: Record<WorkloadType, { key: string; label: string; min: number; max: number; hint?: string }[]> = {
  parallel_sum_squares: [
    { key: 'start', label: 'Range start', min: 0, max: 1_000_000_000 },
    { key: 'end', label: 'Range end', min: 1, max: 1_050_000_000, hint: 'Up to 50,000,000 numbers' },
    { key: 'chunks', label: 'Tasks', min: 1, max: 64 },
  ],
  cpu_benchmark: [
    { key: 'iterations', label: 'Hash iterations', min: 1000, max: 5_000_000 },
    { key: 'chunks', label: 'Tasks', min: 1, max: 64 },
  ],
  batch_numerical: [
    { key: 'vector_size', label: 'Vector size', min: 100, max: 2_000_000 },
    { key: 'chunks', label: 'Tasks', min: 1, max: 64 },
    { key: 'seed', label: 'Seed', min: 0, max: 1_000_000 },
  ],
};

export function SubmitJobForm({
  workloads,
  summary,
  targetMachineId,
  targetLabel,
  onSubmitted,
}: {
  workloads: Workload[];
  summary: CreditSummary;
  targetMachineId?: string;
  targetLabel?: string;
  onSubmitted?: () => void;
}) {
  const navigate = useNavigate();
  const bump = useSession((s) => s.bump);
  const [type, setType] = useState<WorkloadType>(workloads[0]?.workload_type ?? 'parallel_sum_squares');
  const workload = workloads.find((w) => w.workload_type === type) ?? workloads[0];
  const [params, setParams] = useState<Record<string, string>>(() => stringify(workload?.default_params ?? {}));
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const chunks = Math.max(0, Number(params.chunks) || 0);
  const cost = chunks * (workload?.credits_per_task ?? 0);
  const fields = PARAM_FIELDS[type];
  const invalid = useMemo(
    () =>
      fields.find((f) => {
        const v = Number(params[f.key]);
        return params[f.key] === '' || !Number.isInteger(v) || v < f.min || v > f.max;
      }),
    [fields, params],
  );
  const rangeInvalid = type === 'parallel_sum_squares' && Number(params.end) < Number(params.start);
  const insufficient = cost > summary.available;

  const choose = (t: WorkloadType) => {
    setType(t);
    setParams(stringify(workloads.find((w) => w.workload_type === t)?.default_params ?? {}));
    setError(null);
  };

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (invalid || rangeInvalid || insufficient) return;
    setSubmitting(true);
    setError(null);
    try {
      const input: Record<string, number> = {};
      for (const f of fields) input[f.key] = Number(params[f.key]);
      const job = await endpoints.submitJob({ workload_type: type, input_params: input, target_machine_id: targetMachineId });
      toast.success(`Job submitted. ${credits(job.credit_cost)} credits reserved.`);
      bump();
      onSubmitted?.();
      navigate(`/jobs/${job.id}`);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setSubmitting(false);
    }
  };

  if (!workload) return null;
  return (
    <form onSubmit={submit} className="space-y-4">
      <div className="grid gap-2 sm:grid-cols-3">
        {workloads.map((w) => (
          <button
            type="button"
            key={w.workload_type}
            onClick={() => choose(w.workload_type)}
            className={cn(
              'rounded-md border px-3 py-2.5 text-left transition-colors',
              w.workload_type === type ? 'border-accent bg-accent/5' : 'border-line bg-bg hover:border-muted/40',
            )}
          >
            <p className="text-sm font-medium text-fg">{w.title}</p>
            <p className="mt-0.5 text-xs text-muted">{w.credits_per_task} credits / task</p>
          </button>
        ))}
      </div>
      <p className="text-xs text-muted">
        {workload.description} <span className="text-fg/80">Verification:</span> {workload.verification_method}.
      </p>
      <div className="grid gap-3 sm:grid-cols-3">
        {fields.map((f) => (
          <Field key={f.key} label={f.label} hint={f.hint} htmlFor={`p-${f.key}`}>
            <input
              id={`p-${f.key}`}
              className="input tabular-nums"
              inputMode="numeric"
              value={params[f.key] ?? ''}
              onChange={(e) => setParams({ ...params, [f.key]: e.target.value.replace(/[^0-9]/g, '') })}
            />
          </Field>
        ))}
      </div>
      {invalid && <p className="text-xs text-danger">{invalid.label} must be between {invalid.min.toLocaleString()} and {invalid.max.toLocaleString()}.</p>}
      {rangeInvalid && <p className="text-xs text-danger">Range end must be greater than or equal to range start.</p>}

      <div className="flex flex-col gap-3 rounded-md border border-line bg-bg p-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="text-sm">
          <p className="text-muted">
            Cost: <span className="font-semibold tabular-nums text-fg">{credits(cost)} credits</span>
            <span className="text-xs"> ({chunks} tasks × {workload.credits_per_task})</span>
          </p>
          <p className="text-xs text-muted">
            Available {credits(summary.available)} · {targetLabel ? `Runs on ${targetLabel}` : 'Runs on any available peer machine'} · Refunded if it fails
          </p>
        </div>
        <Button type="submit" loading={submitting} disabled={!!invalid || rangeInvalid || insufficient}>
          Reserve {credits(cost)} credits & run
        </Button>
      </div>
      {insufficient && <Alert tone="warning">Not enough available credits. Share your machine to earn more.</Alert>}
      {error && <Alert tone="error">{error}</Alert>}
    </form>
  );
}

function stringify(p: Record<string, number>): Record<string, string> {
  return Object.fromEntries(Object.entries(p).map(([k, v]) => [k, String(v)]));
}

// ------------------------------------------------------------------ connect instructions
/** Address workers should connect to: the site itself (nginx/Caddy proxy /api and /ws). */
export function siteOrigin(): string {
  return import.meta.env.VITE_API_BASE_URL || window.location.origin;
}

export function ConnectInstructions({ connectKey }: { connectKey: string }) {
  const [os, setOs] = useState<'windows' | 'unix'>(() =>
    typeof navigator !== 'undefined' && /Win/i.test(navigator.userAgent) ? 'windows' : 'unix',
  );
  const origin = siteOrigin();
  const zip = `${origin}/downloads/lendr-worker.zip`;
  const windows = [
    `Invoke-WebRequest ${zip} -OutFile lendr-worker.zip`,
    'Expand-Archive lendr-worker.zip -DestinationPath . -Force',
    'cd lendr-worker',
    'py -m pip install -r requirements.txt',
    `py main.py --key ${connectKey} --api-url ${origin}`,
  ].join('\n');
  const unix = [
    `curl -LO ${zip} && unzip -o lendr-worker.zip && cd lendr-worker`,
    'python3 -m pip install -r requirements.txt',
    `python3 main.py --key ${connectKey} --api-url ${origin}`,
  ].join('\n');
  return (
    <div className="space-y-4">
      <Alert tone="warning">Copy this key now. For security it is shown only once. You can generate a new one later.</Alert>
      <CopyBlock label="Connect key" value={connectKey} />
      <div>
        <div className="mb-2 flex items-center justify-between">
          <p className="label mb-0">Run the LendR worker on the computer you want to share</p>
          <div className="flex rounded-md border border-line p-0.5 text-xs">
            {(['windows', 'unix'] as const).map((m) => (
              <button key={m} type="button" onClick={() => setOs(m)} className={cn('rounded px-2 py-0.5', os === m ? 'bg-card text-fg' : 'text-muted')}>
                {m === 'windows' ? 'Windows' : 'macOS / Linux'}
              </button>
            ))}
          </div>
        </div>
        <CopyBlock value={os === 'windows' ? windows : unix} />
        <p className="mt-2 text-xs text-muted">
          Needs Python 3.11 or newer.{' '}
          <a href={zip} className="text-accent hover:underline">Download the worker</a> manually if you prefer;
          it includes a README.
        </p>
      </div>
      <ol className="space-y-1.5 text-sm text-muted">
        <li><span className="text-fg">1.</span> The machine shows <span className="text-success">Online</span> once the worker connects and sends heartbeats.</li>
        <li><span className="text-fg">2.</span> Turn on <span className="text-accent">Sharing</span> to list it in the marketplace and start earning.</li>
        <li><span className="text-fg">3.</span> The worker runs only LendR's built-in, verified tasks, never arbitrary code.</li>
      </ol>
    </div>
  );
}
