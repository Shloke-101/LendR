import { useState } from 'react';
import { Link } from 'react-router-dom';
import { CheckCircle2, Lock } from 'lucide-react';
import { Alert, Badge, Button, CopyBlock, Progress } from '@/components/ui';
import type { CreditSummary, JobStatus, Machine, TxType } from '@/lib/api';
import { credits } from '@/lib/format';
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
