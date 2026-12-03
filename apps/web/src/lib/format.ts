export function credits(n: number): string {
  return n.toLocaleString('en-US');
}

export function bytes(n: number): string {
  if (!n) return '—';
  const gb = n / 1024 ** 3;
  if (gb >= 1) return `${gb.toFixed(gb >= 100 ? 0 : 1)} GB`;
  if (n >= 1024 ** 2) return `${(n / 1024 ** 2).toFixed(n >= 100 * 1024 ** 2 ? 0 : 1)} MB`;
  return `${Math.max(1, Math.round(n / 1024))} KB`;
}

/** API timestamps are UTC; some databases (SQLite in development) drop the zone. */
export function toDate(iso: string): Date {
  return new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(iso) ? iso : `${iso}Z`);
}

export function dateTime(iso: string | null | undefined): string {
  if (!iso) return '—';
  return toDate(iso).toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

export function date(iso: string | null | undefined): string {
  if (!iso) return '—';
  return toDate(iso).toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' });
}

export function ago(iso: string | null | undefined): string {
  if (!iso) return 'never';
  const s = Math.max(0, Math.round((Date.now() - toDate(iso).getTime()) / 1000));
  if (s < 5) return 'just now';
  if (s < 60) return `${s}s ago`;
  const m = Math.round(s / 60);
  if (m < 60) return `${m}m ago`;
  const h = Math.round(m / 60);
  if (h < 24) return `${h}h ago`;
  return `${Math.round(h / 24)}d ago`;
}

export function duration(seconds: number | null | undefined): string {
  if (seconds == null) return '—';
  if (seconds < 1) return `${Math.round(seconds * 1000)} ms`;
  if (seconds < 60) return `${seconds.toFixed(1)} s`;
  const m = Math.floor(seconds / 60);
  return `${m}m ${Math.round(seconds % 60)}s`;
}

export const WORKLOAD_LABEL: Record<string, string> = {
  video_transcode: 'Video encoding',
  blender_render: '3D rendering (Blender)',
  image_batch: 'Image batch processing',
  audio_transcribe: 'Speech-to-text transcription',
  ml_sweep: 'Model training: sweep',
  ml_distributed: 'Model training: distributed',
  parallel_sum_squares: 'Mathematical computation',
  cpu_benchmark: 'CPU benchmark',
  batch_numerical: 'Batch vector calculation',
};

export function rate(multiplier: number): string {
  return `${multiplier.toFixed(2).replace(/\.?0+$/, '') || '0'}×`;
}

export function money(n: number): string {
  return n % 1 === 0 ? n.toLocaleString() : n.toLocaleString(undefined, { maximumFractionDigits: 2 });
}

export const CAPABILITY_LABEL: Record<string, string> = {
  python: 'Python',
  numpy: 'NumPy',
  pillow: 'Images',
  ffmpeg: 'FFmpeg',
  blender: 'Blender',
  whisper: 'Whisper',
  gpu: 'GPU',
  docker: 'Sandbox',
};

export const SPEEDS = {
  cheap: { label: 'Economy', maxRate: 1.0, text: 'Machines at or below the market rate. Lowest cost.' },
  balanced: { label: 'Standard', maxRate: 1.5, text: 'Most machines, up to 1.5× the market rate.' },
  fast: { label: 'Priority', maxRate: 3.0, text: 'The strongest machines first, up to 3× the market rate.' },
} as const;
