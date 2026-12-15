import { useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  ArrowRight,
  Box,
  Cpu,
  FileUp,
  Film,
  FlaskConical,
  Gauge,
  Image as ImageIcon,
  Mic,
  Network,
  ShieldCheck,
  Sigma,
  Star,
  UploadCloud,
  X,
  Zap,
} from 'lucide-react';
import { Badge, Button, Dialog, Field, Progress, Alert } from '@/components/ui';
import { endpoints, errorMessage, type Asset, type DeviceTier, type MarketMachine, type Speed, type Workload, type WorkloadField } from '@/lib/api';
import { bytes, CAPABILITY_LABEL, credits, money, rate, SPEEDS } from '@/lib/format';
import { toast, useSession } from '@/lib/store';
import { cn } from '@/lib/utils';

const ICONS: Record<string, typeof Cpu> = {
  film: Film,
  box: Box,
  image: ImageIcon,
  mic: Mic,
  flask: FlaskConical,
  network: Network,
  sigma: Sigma,
  gauge: Gauge,
  cpu: Cpu,
};

export function ServiceIcon({ icon, className }: { icon: string; className?: string }) {
  const Icon = ICONS[icon] ?? Cpu;
  return (
    <span className={cn('inline-flex h-10 w-10 shrink-0 items-center justify-center text-fg', className)}>
      <Icon className="h-5 w-5" />
    </span>
  );
}

export function CapabilityChips({ caps, className, limit }: { caps: string[]; className?: string; limit?: number }) {
  const shown = caps.filter((c) => c !== 'python');
  const visible = limit ? shown.slice(0, limit) : shown;
  if (!shown.length) return <span className="text-xs text-muted">Built-in tasks only</span>;
  return (
    <div className={cn('flex flex-wrap gap-1', className)}>
      {visible.map((c) => (
        <span key={c} className={cn('rounded border px-1.5 py-0.5 text-[11px] font-medium', c === 'gpu' ? 'border-warning/30 bg-warning/10 text-warning' : 'border-line bg-panel text-muted')}>
          {CAPABILITY_LABEL[c] ?? c}
        </span>
      ))}
      {limit && shown.length > limit && <span className="text-[11px] text-muted">+{shown.length - limit}</span>}
    </div>
  );
}

export function Reputation({ score, verified, className }: { score: number; verified: number; className?: string }) {
  if (verified < 3) {
    return <span className={cn('inline-flex items-center gap-1 text-xs text-muted', className)}>New lender</span>;
  }
  const tone = score >= 90 ? 'text-success' : score >= 70 ? 'text-warning' : 'text-danger';
  return (
    <span className={cn('inline-flex items-center gap-1 text-xs', className)} title={`${verified.toLocaleString()} verified tasks`}>
      <Star className={cn('h-3.5 w-3.5 fill-current', tone)} />
      <span className="font-medium tabular-nums text-fg">{score}</span>
      <span className="text-muted">· {verified.toLocaleString()} tasks</span>
    </span>
  );
}

export function PriceTag({ multiplier, className }: { multiplier: number; className?: string }) {
  const tone = multiplier < 1 ? 'success' : multiplier > 1.5 ? 'warning' : 'neutral';
  return <Badge tone={tone} className={className}>{rate(multiplier)} rate</Badge>;
}

/** Hardware class that caps what a machine's owner may charge. */
export function TierBadge({ tier, label, className }: { tier: DeviceTier; label: string; className?: string }) {
  const tone = tier === 'high_end' || tier === 'performance' ? 'accent' : 'neutral';
  return (
    <span title="Device tier: the hardware class that sets the most this machine can charge" className={className}>
      <Badge tone={tone}>{label}</Badge>
    </span>
  );
}

// ------------------------------------------------------------------ service cards
export function ServiceCard({ w }: { w: Workload }) {
  const navigate = useNavigate();
  return (
    <button
      type="button"
      onClick={() => navigate(`/jobs/new/${w.workload_type}`)}
      className="card group flex h-full flex-col p-4 text-left transition-[border-color,background-color,transform] duration-base ease-out hover:-translate-y-px hover:border-line-strong hover:bg-card"
    >
      <div className="flex items-start justify-between gap-3">
        <ServiceIcon icon={w.icon} className="h-8 w-8 rounded-md border border-line bg-bg text-muted transition-colors duration-fast group-hover:text-fg [&>svg]:h-4 [&>svg]:w-4" />
        <div className="flex flex-wrap justify-end gap-1">
          {w.gpu_recommended && <Badge tone="warning"><Zap className="h-3 w-3" />GPU</Badge>}
          <Badge tone={w.machines_available > 0 ? 'success' : 'neutral'} dot>
            {w.machines_available} online
          </Badge>
        </div>
      </div>
      <p className="mt-3 text-sm font-semibold tracking-tight text-fg">{w.title}</p>
      <p className="mt-1 flex-1 text-xs leading-relaxed text-muted">{w.tagline}</p>
      <div className="mt-4 flex items-center justify-between border-t border-line pt-3 text-xs text-subtle">
        <span>
          <span className="text-sm font-semibold tabular-nums text-fg">{money(w.unit_price)}</span> credits / {w.unit}
        </span>
        <ArrowRight className="h-3.5 w-3.5 -translate-x-1 opacity-0 transition-[opacity,transform] duration-base ease-out group-hover:translate-x-0 group-hover:opacity-100" />
      </div>
    </button>
  );
}

// ------------------------------------------------------------------ speed
export function SpeedPicker({ value, onChange }: { value: Speed; onChange: (s: Speed) => void }) {
  return (
    <div className="grid gap-2 sm:grid-cols-3" role="radiogroup" aria-label="Speed">
      {(Object.keys(SPEEDS) as Speed[]).map((s) => (
        <button
          key={s}
          type="button"
          role="radio"
          aria-checked={value === s}
          onClick={() => onChange(s)}
          className={cn('rounded-md border px-3 py-2.5 text-left transition-colors', value === s ? 'border-accent bg-accent/5' : 'border-line bg-bg hover:border-muted/40')}
        >
          <p className="flex items-center justify-between text-sm font-medium text-fg">
            {SPEEDS[s].label}
            <span className="text-xs font-normal text-muted">≤ {rate(SPEEDS[s].maxRate)}</span>
          </p>
          <p className="mt-0.5 text-xs text-muted">{SPEEDS[s].text}</p>
        </button>
      ))}
    </div>
  );
}

// ------------------------------------------------------------------ dynamic form
export function initialParams(fields: WorkloadField[]): Record<string, unknown> {
  return Object.fromEntries(fields.map((f) => [f.name, f.default ?? (f.type === 'bool' ? false : '')]));
}

export function DynamicFields({
  fields,
  values,
  onChange,
  hidden = [],
}: {
  fields: WorkloadField[];
  values: Record<string, unknown>;
  onChange: (name: string, value: unknown) => void;
  hidden?: string[];
}) {
  const [showAdvanced, setShowAdvanced] = useState(false);
  const visible = fields.filter((f) => !hidden.includes(f.name));
  const basic = visible.filter((f) => !f.advanced);
  const advanced = visible.filter((f) => f.advanced);
  const render = (f: WorkloadField) => {
    const id = `f-${f.name}`;
    const v = values[f.name];
    if (f.type === 'bool') {
      return (
        <label key={f.name} className="flex items-start gap-2.5 rounded-md border border-line bg-bg px-3 py-2.5 text-sm sm:col-span-2">
          <input type="checkbox" className="mt-0.5 h-4 w-4 accent-accent" checked={Boolean(v)} onChange={(e) => onChange(f.name, e.target.checked)} />
          <span>
            <span className="text-fg">{f.label}</span>
            {f.help && <span className="block text-xs text-muted">{f.help}</span>}
          </span>
        </label>
      );
    }
    return (
      <Field key={f.name} label={f.label} hint={f.help} htmlFor={id}>
        {f.type === 'select' ? (
          <select id={id} className="input" value={String(v ?? '')} onChange={(e) => onChange(f.name, e.target.value)}>
            {f.options?.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
          </select>
        ) : (
          <input
            id={id}
            className="input tabular-nums"
            inputMode={f.type === 'text' ? 'text' : 'decimal'}
            value={String(v ?? '')}
            placeholder={f.type === 'text' ? String(f.default ?? '') : undefined}
            onChange={(e) => onChange(f.name, e.target.value)}
          />
        )}
      </Field>
    );
  };
  return (
    <div className="space-y-3">
      <div className="grid gap-3 sm:grid-cols-2">{basic.map(render)}</div>
      {advanced.length > 0 && (
        <div>
          <button type="button" className="text-xs font-medium text-accent hover:underline" onClick={() => setShowAdvanced(!showAdvanced)}>
            {showAdvanced ? 'Hide advanced options' : `Advanced options (${advanced.length})`}
          </button>
          {showAdvanced && <div className="mt-3 grid gap-3 sm:grid-cols-2">{advanced.map(render)}</div>}
        </div>
      )}
    </div>
  );
}

// ------------------------------------------------------------------ uploads
/** Read a media file's duration in the browser (no upload needed). */
export function readMediaDuration(file: File): Promise<number> {
  return new Promise((resolve) => {
    const url = URL.createObjectURL(file);
    const el = document.createElement(file.type.startsWith('audio') ? 'audio' : 'video');
    const done = (value: number) => {
      URL.revokeObjectURL(url);
      resolve(value);
    };
    el.preload = 'metadata';
    el.onloadedmetadata = () => done(Number.isFinite(el.duration) ? el.duration : 0);
    el.onerror = () => done(0);
    window.setTimeout(() => done(0), 15000);
    el.src = url;
  });
}

export interface UploadedFile {
  asset: Asset;
  duration?: number;
}

export function FileDrop({
  label,
  accept,
  help,
  needsDuration,
  value,
  onChange,
}: {
  label: string;
  accept: string[];
  help?: string;
  needsDuration?: boolean;
  value: UploadedFile | null;
  onChange: (f: UploadedFile | null) => void;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [progress, setProgress] = useState<number | null>(null);
  const [name, setName] = useState<string>('');
  const [error, setError] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);

  const handle = async (file: File | undefined) => {
    if (!file) return;
    const ext = '.' + (file.name.split('.').pop() ?? '').toLowerCase();
    if (accept.length && !accept.includes(ext)) {
      setError(`Choose one of: ${accept.join(', ')}`);
      return;
    }
    setError(null);
    setName(file.name);
    setProgress(0);
    try {
      const duration = needsDuration ? await readMediaDuration(file) : undefined;
      if (needsDuration && !duration) {
        setError('Your browser could not read this file’s duration. Try MP4, MOV, MP3 or WAV.');
        setProgress(null);
        return;
      }
      const asset = await endpoints.uploadAsset(file, setProgress);
      onChange({ asset, duration });
    } catch (err) {
      setError(errorMessage(err, 'Upload failed.'));
    } finally {
      setProgress(null);
    }
  };

  if (value) {
    return (
      <div className="flex items-center gap-3 rounded-md border border-accent/30 bg-accent/5 px-3 py-3">
        <FileUp className="h-5 w-5 shrink-0 text-accent" />
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-medium text-fg">{value.asset.filename}</p>
          <p className="text-xs text-muted">
            {bytes(value.asset.size_bytes)}
            {value.duration ? ` · ${Math.floor(value.duration / 60)}m ${Math.round(value.duration % 60)}s` : ''} · uploaded
          </p>
        </div>
        <button type="button" className="rounded p-1 text-muted hover:bg-card hover:text-fg" aria-label="Remove file" onClick={() => onChange(null)}>
          <X className="h-4 w-4" />
        </button>
      </div>
    );
  }

  return (
    <div>
      <p className="label">{label}</p>
      <button
        type="button"
        onClick={() => input.current?.click()}
        onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => { e.preventDefault(); setDragging(false); void handle(e.dataTransfer.files[0]); }}
        disabled={progress !== null}
        className={cn(
          'flex w-full flex-col items-center justify-center gap-2 rounded-md border border-dashed px-4 py-8 text-center transition-colors',
          dragging ? 'border-accent bg-accent/5' : 'border-line bg-bg hover:border-muted/50',
        )}
      >
        <UploadCloud className="h-6 w-6 text-muted" />
        {progress !== null ? (
          <div className="w-full max-w-xs">
            <p className="mb-2 truncate text-sm text-fg">Uploading {name}…</p>
            <Progress value={progress * 100} className="h-1.5" />
          </div>
        ) : (
          <>
            <p className="text-sm text-fg">Drop a file here or <span className="text-accent">browse</span></p>
            <p className="text-xs text-muted">{accept.join(', ')}</p>
          </>
        )}
      </button>
      <input ref={input} type="file" className="hidden" accept={accept.join(',')} onChange={(e) => void handle(e.target.files?.[0] ?? undefined)} />
      {help && <p className="mt-1.5 text-xs text-muted">{help}</p>}
      {error && <p className="mt-1.5 text-xs text-danger">{error}</p>}
    </div>
  );
}

// ------------------------------------------------------------------ rentals
export function RentDialog({ machine, open, onClose }: { machine: MarketMachine; open: boolean; onClose: () => void }) {
  const navigate = useNavigate();
  const profile = useSession((s) => s.profile);
  const bump = useSession((s) => s.bump);
  const [hours, setHours] = useState(2);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const rateH = machine.hourly_rate ?? 0;
  const total = rateH * hours;

  const rent = async () => {
    setBusy(true);
    setError(null);
    try {
      await endpoints.rent(machine.id, hours);
      toast.success(`${machine.public_id} is yours for ${hours} h. Jobs you submit run on it first, with no per-task charge.`);
      bump();
      onClose();
      navigate('/rentals');
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={`Rent ${machine.public_id}`}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>Cancel</Button>
          <Button onClick={rent} loading={busy} disabled={!profile?.borrow_unlocked}>Reserve {credits(total)} credits</Button>
        </>
      }
    >
      <div className="space-y-4">
        <p className="text-sm text-muted">
          While rented, this machine runs only your jobs, with no per-task charges. You pay {credits(rateH)} credits per hour, by the
          minute, and can end early for a refund of the unused time.
        </p>
        <Field label="Hours" htmlFor="rent-hours">
          <input id="rent-hours" type="range" min={1} max={24} value={hours} onChange={(e) => setHours(Number(e.target.value))} className="w-full accent-accent" />
        </Field>
        <div className="flex items-center justify-between rounded-md border border-line bg-bg px-3 py-2.5 text-sm">
          <span className="text-muted">{hours} h × {credits(rateH)}</span>
          <span className="font-semibold tabular-nums text-fg">{credits(total)} credits</span>
        </div>
        {!profile?.borrow_unlocked && <Alert tone="info">Renting unlocks after you earn 1,000 credits. <Link to="/machines" className="underline">Share a machine</Link> to start.</Alert>}
        {error && <Alert tone="error">{error}</Alert>}
      </div>
    </Dialog>
  );
}

export function TrustNote({ text }: { text: string }) {
  return (
    <p className="flex items-start gap-2 text-xs text-muted">
      <ShieldCheck className="mt-0.5 h-3.5 w-3.5 shrink-0 text-subtle" />
      <span>{text}</span>
    </p>
  );
}
