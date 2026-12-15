import { useState } from 'react';
import { Link } from 'react-router-dom';
import { CheckCircle2 } from 'lucide-react';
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
      <p className="flex items-center gap-2 text-sm text-fg">
        <CheckCircle2 className="h-4 w-4 text-success" /> You can borrow now.
      </p>
    );
  }
  return (
    <div>
      <div className="flex items-baseline justify-between gap-3">
        <p className="text-sm font-semibold text-fg">Progress to borrowing</p>
        <p className="text-sm tabular-nums text-muted">
          <span className="font-semibold text-fg">{credits(summary.lifetime_earned)}</span> / {credits(summary.unlock_threshold)} credits
        </p>
      </div>
      <Progress value={pct} className="mt-3" />
      <div className="mt-2 flex justify-between text-xs text-muted">
        <span>{pct.toFixed(0)}%</span>
        <span>{credits(summary.remaining_to_unlock)} to go</span>
      </div>
      {!compact && (
        <p className="mt-3 text-sm text-muted">
          Share your machine to earn credits. You need {credits(summary.unlock_threshold)} before you can borrow.
        </p>
      )}
    </div>
  );
}

/** Platform-funded contribution credits earned in the last 24 hours against the daily cap. */
export function ContributionCap({ summary }: { summary: CreditSummary }) {
  const cap = summary.contribution_daily_cap;
  const earned = Math.min(summary.contribution_earned_today, cap);
  const full = earned >= cap;
  return (
    <div>
      <div className="flex items-baseline justify-between gap-3">
        <p className="text-sm font-semibold text-fg">Contribution credits today</p>
        <p className="text-sm tabular-nums text-muted">
          <span className="font-semibold text-fg">{credits(earned)}</span> / {credits(cap)}
        </p>
      </div>
      <Progress value={(earned * 100) / cap} tone={full ? 'warning' : 'accent'} className="mt-3" />
      <p className="mt-2 text-xs text-muted">
        {full
          ? "Daily limit reached. Your machines still earn from borrowers' jobs; contribution tasks resume as the 24-hour window moves on."
          : "Network contribution tasks pay up to this much in any 24 hours, across all your machines. Borrowers' jobs are not limited."}
      </p>
    </div>
  );
}

export function BorrowLocked({ summary }: { summary: CreditSummary | null }) {
  return (
    <div className="state py-6">
      <p className="text-sm font-medium">You can&apos;t borrow yet</p>
      <p className="mt-1 max-w-md text-sm text-muted">
        Earn {credits(summary?.unlock_threshold ?? 1000)} credits by sharing your machine first.
        {summary && ` You have ${credits(summary.lifetime_earned)} so far.`}
      </p>
      {summary && <Progress value={summary.progress_percent} className="mt-4 max-w-xs" />}
      <Link to="/machines" className="mt-4 inline-block">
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
      <Alert tone="warning">Copy this key now. You won&apos;t see it again (you can make a new one later).</Alert>
      <CopyBlock label="Connect key" value={connectKey} />
      <div>
        <div className="mb-2 flex items-center justify-between">
          <p className="label mb-0">Run this on the computer you want to share</p>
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
          Needs Python 3.11+. Or just <a href={zip} className="underline">download the worker</a>.
        </p>
      </div>
      <ol className="space-y-1.5 text-sm text-muted">
        <li>1. Wait till it says <span className="text-success">Online</span>.</li>
        <li>2. Turn on <span className="text-fg">Sharing</span> to start earning.</li>
      </ol>
    </div>
  );
}
