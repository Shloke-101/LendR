import * as React from 'react';
import { cva, type VariantProps } from 'class-variance-authority';
import { AlertCircle, Check, CheckCircle2, Copy, Info, Loader2, X } from 'lucide-react';
import { cn } from '@/lib/utils';
import { useToasts } from '@/lib/store';

// ------------------------------------------------------------------ motion helpers
export function prefersReducedMotion(): boolean {
  return typeof window !== 'undefined' && Boolean(window.matchMedia?.('(prefers-reduced-motion: reduce)').matches);
}

/** Tween a number towards `value` with an ease-out curve. Jumps straight there when motion is reduced. */
export function useCountUp(value: number, durationMs = 700): number {
  const [shown, setShown] = React.useState(value);
  const from = React.useRef(0);
  React.useEffect(() => {
    if (prefersReducedMotion() || typeof requestAnimationFrame === 'undefined') {
      setShown(value);
      from.current = value;
      return;
    }
    const start = performance.now();
    const origin = from.current;
    let frame = 0;
    const tick = (now: number) => {
      const t = Math.min(1, (now - start) / durationMs);
      const eased = 1 - Math.pow(1 - t, 3);
      setShown(origin + (value - origin) * eased);
      if (t < 1) frame = requestAnimationFrame(tick);
      else from.current = value;
    };
    frame = requestAnimationFrame(tick);
    return () => {
      cancelAnimationFrame(frame);
      from.current = value;
    };
  }, [value, durationMs]);
  return shown;
}

export function AnimatedNumber({ value, format = (n) => Math.round(n).toLocaleString('en-US') }: { value: number; format?: (n: number) => string }) {
  const shown = useCountUp(value);
  return <>{format(shown)}</>;
}

// ------------------------------------------------------------------ Button
const buttonVariants = cva(
  'inline-flex select-none items-center justify-center gap-2 whitespace-nowrap rounded-md text-sm font-medium transition-[background-color,border-color,color,box-shadow,transform] duration-fast ease-out active:scale-[0.98] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/40 focus-visible:ring-offset-2 focus-visible:ring-offset-bg disabled:pointer-events-none disabled:opacity-50',
  {
    variants: {
      variant: {
        primary: 'bg-accent text-on-accent shadow-[0_1px_0_0_rgb(255_255_255/0.25)_inset,0_1px_2px_rgb(0_0_0/0.4)] hover:bg-accent-strong',
        secondary: 'border border-line bg-card text-fg hover:border-line-strong hover:bg-card-hover',
        ghost: 'text-muted hover:bg-card hover:text-fg',
        danger: 'border border-danger/35 bg-danger/10 text-danger hover:border-danger/60 hover:bg-danger/15',
      },
      size: { sm: 'h-8 px-3 text-xs', md: 'h-9 px-3.5', lg: 'h-10 px-5' },
    },
    defaultVariants: { variant: 'primary', size: 'md' },
  },
);

export interface ButtonProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement>,
    VariantProps<typeof buttonVariants> {
  loading?: boolean;
}

export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant, size, loading, disabled, children, ...props }, ref) => (
    <button
      ref={ref}
      className={cn(buttonVariants({ variant, size }), className)}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      {...props}
    >
      {loading && <Loader2 className="h-4 w-4 animate-spin" />}
      {children}
    </button>
  ),
);
Button.displayName = 'Button';

// ------------------------------------------------------------------ Card
export function Card({ className, ...props }: React.HTMLAttributes<HTMLDivElement>) {
  return <section className={cn('card', className)} {...props} />;
}

export function CardHeader({
  title,
  description,
  action,
  className,
}: {
  title: React.ReactNode;
  description?: React.ReactNode;
  action?: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={cn('flex items-center justify-between gap-4 border-b border-line px-5 py-3.5', className)}>
      <div className="min-w-0">
        <h2 className="text-sm font-semibold tracking-tight text-fg">{title}</h2>
        {description && <p className="mt-0.5 text-xs text-muted">{description}</p>}
      </div>
      {action && <div className="shrink-0 text-xs">{action}</div>}
    </div>
  );
}

// ------------------------------------------------------------------ Badge
const badgeTones = {
  neutral: 'border-line bg-card text-muted',
  success: 'border-success/25 bg-success/10 text-success',
  accent: 'border-line-strong bg-card-hover text-fg',
  warning: 'border-warning/25 bg-warning/10 text-warning',
  danger: 'border-danger/25 bg-danger/10 text-danger',
};

export function Badge({
  tone = 'neutral',
  dot,
  children,
  className,
}: {
  tone?: keyof typeof badgeTones;
  dot?: boolean;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <span
      className={cn(
        'inline-flex h-5 items-center gap-1.5 whitespace-nowrap rounded-full border px-2 text-2xs font-medium',
        badgeTones[tone],
        className,
      )}
    >
      {dot && (tone === 'success' ? <span className="live-dot !h-1.5 !w-1.5" /> : <span className="h-1.5 w-1.5 rounded-full bg-current" />)}
      {children}
    </span>
  );
}

// ------------------------------------------------------------------ Progress
export function Progress({ value, tone = 'accent', className }: { value: number; tone?: 'accent' | 'success' | 'warning'; className?: string }) {
  const color = { accent: 'bg-fg', success: 'bg-success', warning: 'bg-warning' }[tone];
  const pct = Math.min(100, Math.max(0, value));
  return (
    <div className={cn('h-1.5 w-full overflow-hidden rounded-full bg-card-hover', className)} role="progressbar" aria-valuenow={Math.round(value)} aria-valuemin={0} aria-valuemax={100}>
      <div className={cn('animate-grow h-full rounded-full transition-[width] duration-slow ease-out', color)} style={{ width: `${pct}%` }} />
    </div>
  );
}

// ------------------------------------------------------------------ States
export function Spinner({ className }: { className?: string }) {
  return <Loader2 className={cn('h-5 w-5 animate-spin text-muted', className)} />;
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={cn('skeleton h-3', className)} aria-hidden />;
}

export function LoadingBlock({ label = 'Loading…', rows = 3 }: { label?: string; rows?: number }) {
  const widths = ['w-2/3', 'w-1/2', 'w-5/6', 'w-1/3'];
  return (
    <div className="state space-y-3 py-5" role="status" aria-live="polite">
      <span className="sr-only">{label}</span>
      {Array.from({ length: rows }, (_, i) => (
        <Skeleton key={i} className={widths[i % widths.length]} />
      ))}
    </div>
  );
}

export function EmptyState({
  icon: Icon,
  title,
  description,
  action,
}: {
  icon?: React.ComponentType<{ className?: string }>;
  title: string;
  description?: React.ReactNode;
  action?: React.ReactNode;
}) {
  return (
    <div className="state animate-fade py-8">
      {Icon && (
        <span className="mb-3 inline-flex h-8 w-8 items-center justify-center rounded-md border border-line bg-card text-muted">
          <Icon className="h-4 w-4" />
        </span>
      )}
      <p className="text-sm font-medium text-fg">{title}</p>
      {description && <p className="mt-1 max-w-sm text-sm text-muted">{description}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className="state animate-fade flex flex-col items-start gap-3 py-6">
      <p className="flex items-start gap-2 text-sm text-fg">
        <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-danger" />
        <span className="max-w-md">{message}</span>
      </p>
      {onRetry && (
        <Button variant="secondary" size="sm" onClick={onRetry}>
          Try again
        </Button>
      )}
    </div>
  );
}

export function Alert({ tone = 'info', children, className }: { tone?: 'info' | 'warning' | 'error' | 'success'; children: React.ReactNode; className?: string }) {
  // Body text stays high-contrast foreground; only the icon and edge carry the tone.
  const styles = {
    info: 'border-line bg-card [&>svg]:text-muted',
    warning: 'border-warning/30 bg-warning/[0.06] [&>svg]:text-warning',
    error: 'border-danger/30 bg-danger/[0.06] [&>svg]:text-danger',
    success: 'border-success/30 bg-success/[0.06] [&>svg]:text-success',
  }[tone];
  const Icon = tone === 'success' ? CheckCircle2 : tone === 'info' ? Info : AlertCircle;
  return (
    <div role={tone === 'error' ? 'alert' : undefined} className={cn('animate-fade flex gap-2.5 rounded-md border px-3 py-2.5 text-sm text-fg', styles, className)}>
      <Icon className="mt-0.5 h-4 w-4 shrink-0" />
      <div className="min-w-0">{children}</div>
    </div>
  );
}

// ------------------------------------------------------------------ Stat
const NUMERIC = /^-?[\d,]+(\.\d+)?$/;

export function Stat({ label, value, hint, className }: { label: string; value: React.ReactNode; hint?: React.ReactNode; className?: string }) {
  // Plain numbers (or "1,234"-style strings) count up when they first appear or change.
  let display = value;
  if (typeof value === 'number') display = <AnimatedNumber value={value} />;
  else if (typeof value === 'string' && NUMERIC.test(value) && !value.includes('.')) {
    display = <AnimatedNumber value={Number(value.replace(/,/g, ''))} />;
  }
  return (
    <div className={cn('min-w-0', className)}>
      <p className="text-xs text-muted">{label}</p>
      <p className="mt-1.5 truncate text-2xl font-semibold tracking-tight tabular-nums text-fg">{display}</p>
      {hint && <p className="mt-1 truncate text-xs text-subtle">{hint}</p>}
    </div>
  );
}

export function PageHeader({ title, description, action, eyebrow }: { title: string; description?: React.ReactNode; action?: React.ReactNode; eyebrow?: React.ReactNode }) {
  return (
    <div className="mb-8 flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
      <div className="min-w-0">
        {eyebrow && <p className="eyebrow mb-2">{eyebrow}</p>}
        <h1 className="text-2xl font-semibold tracking-tight text-fg">{title}</h1>
        {description && <p className="mt-1.5 max-w-2xl text-sm text-muted">{description}</p>}
      </div>
      {action && <div className="flex shrink-0 gap-2">{action}</div>}
    </div>
  );
}

// ------------------------------------------------------------------ Form
export function Field({ label, error, hint, children, htmlFor }: { label: string; error?: string | null; hint?: string; children: React.ReactNode; htmlFor?: string }) {
  return (
    <div>
      <label className="label" htmlFor={htmlFor}>
        {label}
      </label>
      {children}
      {error ? <p className="animate-fade mt-1.5 text-xs text-danger">{error}</p> : hint ? <p className="mt-1.5 text-xs text-subtle">{hint}</p> : null}
    </div>
  );
}

export function Toggle({ checked, onChange, disabled, label }: { checked: boolean; onChange: (v: boolean) => void; disabled?: boolean; label: string }) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className={cn(
        'relative inline-flex h-5 w-9 shrink-0 items-center rounded-full border transition-colors duration-base ease-out disabled:opacity-50',
        checked ? 'border-accent bg-accent' : 'border-line-strong bg-card',
      )}
    >
      <span
        className={cn(
          'inline-block h-3.5 w-3.5 rounded-full shadow-sm transition-transform duration-base ease-out',
          checked ? 'translate-x-[18px] bg-bg' : 'translate-x-[2px] bg-muted',
        )}
      />
    </button>
  );
}

// ------------------------------------------------------------------ Copy
export function CopyBlock({ value, label, mono = true }: { value: string; label?: string; mono?: boolean }) {
  const [copied, setCopied] = React.useState(false);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      /* clipboard unavailable: user can still select the text */
    }
  };
  return (
    <div>
      {label && <p className="label">{label}</p>}
      <div className="group flex items-start gap-2 rounded-md border border-line bg-bg p-3">
        <code className={cn('min-w-0 flex-1 whitespace-pre-wrap break-all text-xs leading-relaxed text-fg', mono && 'font-mono')}>{value}</code>
        <button
          type="button"
          onClick={copy}
          className="shrink-0 rounded p-1 text-subtle transition-colors duration-fast hover:bg-card hover:text-fg"
          aria-label={copied ? 'Copied' : 'Copy'}
        >
          {copied ? <Check className="animate-fade h-3.5 w-3.5 text-success" /> : <Copy className="h-3.5 w-3.5" />}
        </button>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ Dialog
export function Dialog({ open, onClose, title, children, footer, wide }: { open: boolean; onClose: () => void; title: string; children: React.ReactNode; footer?: React.ReactNode; wide?: boolean }) {
  React.useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose();
    window.addEventListener('keydown', onKey);
    const overflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => {
      window.removeEventListener('keydown', onKey);
      document.body.style.overflow = overflow;
    };
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="animate-fade fixed inset-0 z-50 flex items-end justify-center bg-black/70 p-0 backdrop-blur-[2px] sm:items-center sm:p-4" onMouseDown={onClose}>
      <div
        role="dialog"
        aria-modal="true"
        aria-label={title}
        className={cn('animate-dialog max-h-[92vh] w-full overflow-y-auto rounded-t-xl border border-line bg-panel shadow-pop sm:rounded-xl', wide ? 'sm:max-w-2xl' : 'sm:max-w-md')}
        onMouseDown={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between border-b border-line px-5 py-3.5">
          <h2 className="text-sm font-semibold tracking-tight">{title}</h2>
          <button onClick={onClose} className="rounded p-1 text-subtle transition-colors duration-fast hover:bg-card hover:text-fg" aria-label="Close">
            <X className="h-4 w-4" />
          </button>
        </div>
        <div className="px-5 py-4">{children}</div>
        {footer && <div className="flex justify-end gap-2 border-t border-line bg-bg/40 px-5 py-3">{footer}</div>}
      </div>
    </div>
  );
}

export function ConfirmDialog({
  open,
  title,
  message,
  confirmLabel = 'Confirm',
  danger,
  loading,
  onConfirm,
  onClose,
}: {
  open: boolean;
  title: string;
  message: React.ReactNode;
  confirmLabel?: string;
  danger?: boolean;
  loading?: boolean;
  onConfirm: () => void;
  onClose: () => void;
}) {
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={title}
      footer={
        <>
          <Button variant="secondary" onClick={onClose} disabled={loading}>
            Cancel
          </Button>
          <Button variant={danger ? 'danger' : 'primary'} onClick={onConfirm} loading={loading}>
            {confirmLabel}
          </Button>
        </>
      }
    >
      <div className="text-sm text-muted">{message}</div>
    </Dialog>
  );
}

// ------------------------------------------------------------------ Tabs
/** Underlined tabs; the indicator slides between options instead of jumping. */
export function Tabs<T extends string>({ value, onChange, options }: { value: T; onChange: (v: T) => void; options: { value: T; label: string; count?: number }[] }) {
  const refs = React.useRef(new Map<T, HTMLButtonElement>());
  const [bar, setBar] = React.useState<{ left: number; width: number } | null>(null);
  React.useLayoutEffect(() => {
    const el = refs.current.get(value);
    if (el) setBar({ left: el.offsetLeft, width: el.offsetWidth });
  }, [value, options.length]);
  return (
    <div className="relative flex gap-1 overflow-x-auto overflow-y-hidden border-b border-line" role="tablist">
      {options.map((o) => (
        <button
          key={o.value}
          ref={(el) => {
            if (el) refs.current.set(o.value, el);
          }}
          role="tab"
          aria-selected={value === o.value}
          onClick={() => onChange(o.value)}
          className={cn(
            'flex items-center gap-1.5 whitespace-nowrap px-3 py-2.5 text-sm transition-colors duration-fast',
            value === o.value ? 'text-fg' : 'text-muted hover:text-fg',
          )}
        >
          {o.label}
          {o.count !== undefined && <span className="rounded border border-line bg-card px-1.5 text-2xs tabular-nums text-muted">{o.count}</span>}
        </button>
      ))}
      {bar && (
        <span
          aria-hidden
          className="pointer-events-none absolute bottom-0 h-px bg-fg transition-[left,width] duration-base ease-out"
          style={{ left: bar.left, width: bar.width }}
        />
      )}
    </div>
  );
}

// ------------------------------------------------------------------ Toaster
export function Toaster() {
  const { toasts, dismiss } = useToasts();
  return (
    <div className="pointer-events-none fixed bottom-4 right-4 z-[60] flex w-[calc(100%-2rem)] max-w-sm flex-col gap-2" aria-live="polite">
      {toasts.map((t) => (
        <div
          key={t.id}
          role="status"
          className="animate-toast pointer-events-auto flex items-start gap-2.5 rounded-lg border border-line bg-panel px-3.5 py-3 text-sm shadow-pop"
        >
          {t.kind === 'success' ? <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-success" /> : t.kind === 'error' ? <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-danger" /> : <Info className="mt-0.5 h-4 w-4 shrink-0 text-muted" />}
          <p className="flex-1 text-fg">{t.message}</p>
          <button onClick={() => dismiss(t.id)} className="text-subtle transition-colors duration-fast hover:text-fg" aria-label="Dismiss">
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      ))}
    </div>
  );
}
