import { useEffect, useMemo, useState } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { ArrowLeft, Cpu, Info } from 'lucide-react';
import { Alert, Badge, Button, Card, CardHeader, ErrorState, Field, LoadingBlock, PageHeader, Spinner } from '@/components/ui';
import { BorrowLocked } from '@/components/domain';
import { DynamicFields, FileDrop, initialParams, ServiceCard, ServiceIcon, SpeedPicker, TrustNote, type UploadedFile } from '@/components/market';
import { useApi } from '@/hooks/useApi';
import { endpoints, errorMessage, type JobRequest, type Quote, type Speed, type Workload } from '@/lib/api';
import { credits, money, rate, SPEEDS } from '@/lib/format';
import { toast, useSession } from '@/lib/store';

export function NewJobPage() {
  const { workload: workloadType } = useParams();
  const workloads = useApi(endpoints.workloads);

  if (workloads.loading) return <LoadingBlock />;
  if (workloads.error) return <Card><ErrorState message={workloads.error} onRetry={workloads.reload} /></Card>;
  const workload = workloads.data?.find((w) => w.workload_type === workloadType);

  if (!workload) {
    return (
      <div>
        <PageHeader title="New job" description="Choose what you want to run. Each service splits your job across member machines and verifies the result." />
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {(workloads.data ?? []).map((w) => <ServiceCard key={w.workload_type} w={w} />)}
        </div>
      </div>
    );
  }
  return <JobForm key={workload.workload_type} workload={workload} />;
}

function JobForm({ workload }: { workload: Workload }) {
  const navigate = useNavigate();
  const [search] = useSearchParams();
  const targetId = search.get('machine') ?? undefined;
  const bump = useSession((s) => s.bump);
  const summary = useApi(endpoints.credits);
  const circles = useApi(endpoints.circles);
  const target = useApi(() => (targetId ? endpoints.marketMachine(targetId) : Promise.resolve(null)), [targetId]);

  const [title, setTitle] = useState('');
  const [file, setFile] = useState<UploadedFile | null>(null);
  const [params, setParams] = useState<Record<string, unknown>>(() => initialParams(workload.fields));
  const [speed, setSpeed] = useState<Speed>('balanced');
  const [circleId, setCircleId] = useState('');
  const [quote, setQuote] = useState<Quote | null>(null);
  const [quoteError, setQuoteError] = useState<string | null>(null);
  const [quoting, setQuoting] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);

  const needsFile = workload.file_input !== null;
  const maxRate = target.data ? Math.max(0.25, target.data.rate_multiplier) : SPEEDS[speed].maxRate;

  const request: JobRequest | null = useMemo(() => {
    if (needsFile && !file) return null;
    const input = { ...params };
    if (file?.duration) input.duration_seconds = Math.round(file.duration * 1000) / 1000;
    return {
      workload_type: workload.workload_type,
      input_params: input,
      title: title.trim() || undefined,
      asset_id: file?.asset.id,
      max_rate: maxRate,
      speed,
      circle_id: circleId || undefined,
      target_machine_id: targetId,
    };
  }, [needsFile, file, params, workload.workload_type, title, maxRate, speed, circleId, targetId]);

  useEffect(() => {
    if (!request) {
      setQuote(null);
      return;
    }
    let cancelled = false;
    setQuoting(true);
    const t = window.setTimeout(async () => {
      try {
        const q = await endpoints.quoteJob(request);
        if (!cancelled) {
          setQuote(q);
          setQuoteError(null);
        }
      } catch (err) {
        if (!cancelled) {
          setQuote(null);
          setQuoteError(errorMessage(err));
        }
      } finally {
        if (!cancelled) setQuoting(false);
      }
    }, 450);
    return () => {
      cancelled = true;
      window.clearTimeout(t);
    };
  }, [request]);

  const locked = summary.data && !summary.data.borrow_unlocked;
  const insufficient = quote && summary.data ? quote.reserved_cost > summary.data.available : false;

  const submit = async () => {
    if (!request) return;
    setSubmitting(true);
    setSubmitError(null);
    try {
      const job = await endpoints.submitJob(request);
      toast.success(`Job submitted. ${credits(job.credit_cost)} credits reserved.`);
      bump();
      navigate(`/jobs/${job.id}`);
    } catch (err) {
      setSubmitError(errorMessage(err));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div>
      <Link to="/jobs/new" className="mb-3 inline-flex items-center gap-1 text-sm text-muted hover:text-fg"><ArrowLeft className="h-4 w-4" /> All services</Link>
      <div className="mb-6 flex items-start gap-4">
        <ServiceIcon icon={workload.icon} className="h-12 w-12" />
        <div className="min-w-0">
          <p className="text-xs font-medium uppercase tracking-wider text-muted">{workload.category}</p>
          <h1 className="text-2xl font-semibold tracking-tight">{workload.title}</h1>
          <p className="mt-1 max-w-2xl text-sm text-muted">{workload.description}</p>
        </div>
      </div>

      {locked && <div className="mb-4"><Card><BorrowLocked summary={summary.data ?? null} /></Card></div>}

      <div className="grid gap-4 lg:grid-cols-3">
        <div className="space-y-4 lg:col-span-2">
          <Card>
            <CardHeader title="1. Input" description={needsFile ? workload.file_input?.label : 'Set the job parameters.'} />
            <div className="space-y-4 p-5">
              <Field label="Job name (optional)" htmlFor="job-title">
                <input id="job-title" className="input" maxLength={120} placeholder={workload.title} value={title} onChange={(e) => setTitle(e.target.value)} />
              </Field>
              {workload.file_input && (
                <FileDrop
                  label={workload.file_input.label}
                  accept={workload.file_input.accept}
                  help={workload.file_input.help}
                  needsDuration={workload.file_input.needs_duration}
                  value={file}
                  onChange={setFile}
                />
              )}
            </div>
          </Card>

          <Card>
            <CardHeader title="2. Settings" />
            <div className="p-5">
              <DynamicFields fields={workload.fields} values={params} onChange={(k, v) => setParams((p) => ({ ...p, [k]: v }))} hidden={['duration_seconds']} />
            </div>
          </Card>

          <Card>
            <CardHeader title="3. Where it runs" description="Choose how much you are willing to pay; the reservation is refunded for anything cheaper." />
            <div className="space-y-4 p-5">
              {target.data ? (
                <Alert tone="info">
                  Runs only on <Link to={`/marketplace/${target.data.id}`} className="font-mono underline">{target.data.public_id}</Link>, priced at {rate(target.data.rate_multiplier)} the market rate.
                </Alert>
              ) : (
                <SpeedPicker value={speed} onChange={setSpeed} />
              )}
              {(circles.data?.length ?? 0) > 0 && !targetId && (
                <Field label="Run only inside a circle (optional)" htmlFor="circle">
                  <select id="circle" className="input" value={circleId} onChange={(e) => setCircleId(e.target.value)}>
                    <option value="">Any machine on the network</option>
                    {circles.data!.map((c) => <option key={c.id} value={c.id}>{c.name} ({c.members.length} members)</option>)}
                  </select>
                </Field>
              )}
            </div>
          </Card>
        </div>

        <div className="lg:sticky lg:top-20 lg:self-start">
          <Card>
            <CardHeader title="Quote" action={quoting ? <Spinner className="h-4 w-4" /> : null} />
            <div className="space-y-4 p-5">
              {!request ? (
                <p className="text-sm text-muted">Upload your file to get a price.</p>
              ) : quoteError ? (
                <Alert tone="error">{quoteError}</Alert>
              ) : !quote ? (
                <p className="text-sm text-muted">Calculating…</p>
              ) : (
                <>
                  <p className="text-sm text-fg">{quote.summary}</p>
                  <dl className="space-y-2 text-sm">
                    <Row label="Tasks" value={quote.tasks.toLocaleString()} />
                    <Row label="Work" value={`${quote.units.toLocaleString()} ${quote.units === 1 ? workload.unit : workload.unit_plural}`} />
                    <Row label="Market rate" value={`${money(quote.unit_price)} credits / ${workload.unit}`} />
                    <Row label="At market rate" value={`≈ ${credits(Math.ceil(quote.units * quote.unit_price))} credits`} />
                    <Row label={`Reserved (≤ ${rate(quote.max_rate)})`} value={<span className="font-semibold">{credits(quote.reserved_cost)} credits</span>} />
                  </dl>
                  <div className="flex items-center gap-2 text-xs">
                    <Cpu className="h-3.5 w-3.5 text-muted" />
                    {quote.machines_available > 0 ? (
                      <span className="text-muted"><span className="text-success">{quote.machines_available}</span> matching machine{quote.machines_available === 1 ? '' : 's'} online now</span>
                    ) : (
                      <span className="text-warning">No matching machine is online. The job will wait in the queue.</span>
                    )}
                  </div>
                  {summary.data && (
                    <p className="text-xs text-muted">Available balance: <span className="tabular-nums text-fg">{credits(summary.data.available)}</span> credits</p>
                  )}
                  {insufficient && <Alert tone="warning">Not enough available credits for this reservation.</Alert>}
                </>
              )}
              {submitError && <Alert tone="error">{submitError}</Alert>}
              <Button className="w-full" size="lg" onClick={submit} loading={submitting} disabled={!quote || !!locked || insufficient}>
                {quote ? `Reserve ${credits(quote.reserved_cost)} credits & run` : 'Run job'}
              </Button>
              <div className="space-y-2 border-t border-line pt-3">
                <TrustNote text={`Verification: ${workload.verification_method}.`} />
                <p className="flex items-start gap-2 text-xs text-muted"><Info className="mt-0.5 h-3.5 w-3.5 shrink-0" /><span>You get: {workload.outputs.replace(/\.$/, '')}.</span></p>
                <div className="flex flex-wrap gap-1">
                  {workload.requires.filter((r) => r !== 'python').map((r) => <Badge key={r}>{r}</Badge>)}
                  {workload.gpu_recommended && <Badge tone="warning">GPU recommended</Badge>}
                </div>
              </div>
            </div>
          </Card>
        </div>
      </div>
    </div>
  );
}

function Row({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="flex items-baseline justify-between gap-3">
      <dt className="text-muted">{label}</dt>
      <dd className="text-right tabular-nums text-fg">{value}</dd>
    </div>
  );
}
