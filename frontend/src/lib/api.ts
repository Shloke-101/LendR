import axios, { AxiosError } from 'axios';

// Empty base URL = same origin (Vite proxy in dev, nginx in Docker).
export const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || '';

export function wsUrl(path: string): string {
  if (API_BASE_URL) return API_BASE_URL.replace(/^http/, 'ws') + path;
  const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  return `${proto}//${window.location.host}${path}`;
}

export const TOKEN_KEY = 'lendr_token';

export const api = axios.create({ baseURL: API_BASE_URL, timeout: 15000 });

api.interceptors.request.use((config) => {
  const token = localStorage.getItem(TOKEN_KEY);
  if (token) config.headers.Authorization = `Bearer ${token}`;
  return config;
});

/** Human-readable message from any API error. */
export function errorMessage(err: unknown, fallback = 'Something went wrong. Please try again.'): string {
  if (err instanceof AxiosError) {
    if (!err.response) return 'Cannot reach the LendR API. Check that the backend is running.';
    const detail = (err.response.data as { detail?: unknown } | undefined)?.detail;
    if (typeof detail === 'string') return detail;
    if (Array.isArray(detail) && detail.length) return String(detail[0]?.msg ?? fallback);
    return fallback;
  }
  return err instanceof Error ? err.message : fallback;
}

// ------------------------------------------------------------------ types
export interface User {
  id: string;
  full_name: string;
  email: string;
  created_at: string;
  borrow_unlocked: boolean;
  borrow_unlocked_at: string | null;
}

export interface Profile extends User {
  available_credits: number;
  reserved_credits: number;
  lifetime_earned: number;
  lifetime_spent: number;
  unlock_threshold: number;
}

export interface Health {
  status: string;
  dependencies: { postgres: { status: string }; redis: { status: string } };
}

export interface Machine {
  id: string;
  name: string;
  public_id: string;
  status: 'online' | 'paused' | 'busy' | 'offline';
  connected: boolean;
  is_sharing: boolean;
  ever_connected: boolean;
  operating_system: string;
  cpu_model: string;
  cpu_cores: number;
  total_ram: number;
  available_ram: number;
  cpu_usage: number;
  ram_usage: number;
  gpu_info: string | null;
  worker_version: string | null;
  current_workload: string | null;
  last_heartbeat: string | null;
  created_at: string;
  tasks_completed: number;
  credits_earned: number;
  capabilities: string[];
  rate_multiplier: number;
  hourly_rate: number | null;
  visibility: 'public' | 'circle';
  circle_id: string | null;
  accepted_workloads: string[] | null;
  reputation: number;
  verified_tasks: number;
  failed_verifications: number;
  rented_until: string | null;
  /** Device tier from the reported hardware, and the price caps it allows. */
  device_tier: DeviceTier;
  device_tier_label: string;
  max_rate_multiplier: number;
  max_hourly_rate: number;
}

export type DeviceTier = 'basic' | 'standard' | 'performance' | 'high_end';

export interface ListingUpdate {
  rate_multiplier: number;
  hourly_rate: number | null;
  visibility: 'public' | 'circle';
  circle_id: string | null;
  accepted_workloads: string[] | null;
}

export interface MachineTask {
  task_id: string;
  job_id: string;
  job_kind: 'platform' | 'borrow';
  workload_type: string;
  status: string;
  duration_ms: number | null;
  credits_earned: number;
  completed_at: string | null;
}

export interface MachineDetail extends Machine {
  recent_tasks: MachineTask[];
}

export interface MarketMachine {
  id: string;
  public_id: string;
  status: string;
  available_now: boolean;
  operating_system: string;
  cpu_model: string;
  cpu_cores: number;
  available_cores: number;
  total_ram: number;
  available_ram: number;
  cpu_usage: number;
  gpu_available: boolean;
  gpu_info: string | null;
  last_heartbeat: string | null;
  credits_per_task: number;
  tasks_completed: number;
  is_own: boolean;
  capabilities: string[];
  rate_multiplier: number;
  hourly_rate: number | null;
  rentable: boolean;
  rented: boolean;
  rented_by_you: boolean;
  device_tier: DeviceTier;
  device_tier_label: string;
  reputation: number;
  verified_tasks: number;
  visibility: string;
  circle_name: string | null;
  accepted_workloads: string[] | null;
}

export interface MarketMachineDetail extends MarketMachine {
  listed: boolean;
  member_since: string;
}

export type WorkloadType = string;

export interface WorkloadField {
  name: string;
  label: string;
  type: 'int' | 'float' | 'select' | 'bool' | 'text';
  default?: string | number | boolean;
  min?: number;
  max?: number;
  step?: number;
  options?: { value: string; label: string }[];
  help?: string;
  advanced?: boolean;
}

export interface Workload {
  workload_type: WorkloadType;
  title: string;
  category: string;
  tagline: string;
  description: string;
  icon: string;
  unit: string;
  unit_plural: string;
  unit_price: number;
  requires: string[];
  gpu_recommended: boolean;
  fields: WorkloadField[];
  file_input: { label: string; accept: string[]; help: string; needs_duration: boolean } | null;
  verification_method: string;
  outputs: string;
  use_cases: string[];
  machines_available: number;
  credits_per_task: number;
  default_params: Record<string, unknown>;
  default_cost: number;
}

export type Speed = 'cheap' | 'balanced' | 'fast';

export interface JobRequest {
  workload_type: WorkloadType;
  input_params: Record<string, unknown>;
  target_machine_id?: string;
  title?: string;
  asset_id?: string;
  max_rate?: number;
  speed?: Speed;
  circle_id?: string;
}

export interface Quote {
  workload_type: string;
  summary: string;
  tasks: number;
  units: number;
  unit: string;
  unit_price: number;
  max_rate: number;
  min_cost: number;
  reserved_cost: number;
  machines_available: number;
  params: Record<string, unknown>;
}

export interface Asset {
  id: string;
  filename: string;
  size_bytes: number;
  content_type: string;
  sha256: string;
  created_at: string;
}

export interface OutputFile {
  id: string;
  filename: string;
  kind: 'result' | 'preview';
  size_bytes: number;
  content_type: string;
  url: string;
}

export interface Rental {
  id: string;
  role: 'renter' | 'owner';
  machine_id: string;
  machine_public_id: string;
  machine_name: string | null;
  hours: number;
  hourly_rate: number;
  reserved: number;
  charged: number;
  cost_so_far: number;
  status: 'active' | 'completed' | 'ended_early';
  starts_at: string;
  ends_at: string;
  ended_at: string | null;
}

export interface CircleMember {
  user_id: string;
  full_name: string;
  role: 'owner' | 'member';
  joined_at: string;
  machines_shared: number;
}

export interface Circle {
  id: string;
  name: string;
  role: 'owner' | 'member';
  invite_code: string | null;
  members: CircleMember[];
  machines_shared: number;
  created_at: string;
}

export interface Task {
  id: string;
  task_index: number;
  status: string;
  phase: string;
  units: number;
  price: number;
  machine_public_id: string | null;
  input_data: Record<string, unknown>;
  output_data: Record<string, unknown> | null;
  retry_count: number;
  error_message: string | null;
  started_at: string | null;
  completed_at: string | null;
}

export type JobStatus = 'pending' | 'running' | 'completed' | 'failed' | 'cancelled';

export interface Job {
  id: string;
  title: string;
  workload_type: WorkloadType;
  workload_title: string;
  category: string;
  status: JobStatus;
  phase: string;
  total_tasks: number;
  completed_tasks: number;
  input_params: Record<string, unknown>;
  result_data: Record<string, unknown> | null;
  error_message: string | null;
  credit_cost: number;
  credit_spent: number;
  unit_price: number;
  max_rate: number;
  speed: Speed;
  circle_id: string | null;
  target_machine_public_id: string | null;
  assigned_machines: string[];
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
  duration_seconds: number | null;
}

export interface JobDetail extends Job {
  tasks: Task[];
}

export interface CreditSummary {
  available: number;
  reserved: number;
  lifetime_earned: number;
  lifetime_spent: number;
  unlock_threshold: number;
  remaining_to_unlock: number;
  progress_percent: number;
  borrow_unlocked: boolean;
  borrow_unlocked_at: string | null;
  platform_reward_per_task: number;
  borrow_credits_per_task: number;
  /** Contribution credits earned in the last 24 hours, and the cap (0 = no cap). */
  contribution_earned_today: number;
  contribution_daily_cap: number;
}

export type TxType = 'earn' | 'reserve' | 'spend' | 'refund';

export interface CreditTx {
  id: string;
  type: TxType;
  amount: number;
  available_change: number;
  available_after: number;
  reserved_after: number;
  description: string;
  job_id: string | null;
  machine_name: string | null;
  created_at: string;
}

export interface TxPage {
  items: CreditTx[];
  total: number;
  limit: number;
  offset: number;
}

export interface DailyCredits {
  date: string;
  earned: number;
  spent: number;
}

export interface RecentJob {
  id: string;
  kind: 'platform' | 'borrow';
  workload_title: string;
  machines: string[];
  tasks: number;
  duration_seconds: number | null;
  completed_at: string | null;
}

export interface NetworkStats {
  connected_machines: number;
  sharing_machines: number;
  available_machines: number;
  available_cores: number;
  available_ram: number;
  active_tasks: number;
  active_jobs: number;
  completed_jobs_24h: number;
  total_users: number;
  recent_completed: RecentJob[];
}

export interface Notification {
  id: string;
  kind: string;
  title: string;
  body: string;
  link: string;
  read: boolean;
  created_at: string;
}

export interface WorkerSettings {
  max_cpu_percent: number;
  max_ram_percent: number;
  battery_restrictions: boolean;
  updated_at?: string;
}

// ------------------------------------------------------------------ calls
const get = async <T>(url: string, params?: Record<string, unknown>) =>
  (await api.get<T>(url, { params })).data;
const post = async <T>(url: string, body?: unknown) => (await api.post<T>(url, body)).data;

export const endpoints = {
  health: () => get<Health>('/health'),

  register: (body: { full_name: string; email: string; password: string; confirm_password: string }) =>
    post<{ access_token: string; user: User }>('/api/v1/auth/register', body),
  login: (body: { email: string; password: string }) =>
    post<{ access_token: string; user: User }>('/api/v1/auth/login', body),
  me: () => get<Profile>('/api/v1/users/me'),
  updateMe: async (full_name: string) => (await api.patch<Profile>('/api/v1/users/me', { full_name })).data,
  changePassword: (body: { current_password: string; new_password: string; confirm_password: string }) =>
    post<void>('/api/v1/users/me/password', body),

  machines: () => get<Machine[]>('/api/v1/machines'),
  machine: (id: string) => get<MachineDetail>(`/api/v1/machines/${id}`),
  addMachine: (name: string) => post<{ machine: Machine; connect_key: string }>('/api/v1/machines', { name }),
  setSharing: (id: string, is_sharing: boolean) => post<Machine>(`/api/v1/machines/${id}/sharing`, { is_sharing }),
  rotateKey: (id: string) => post<{ machine: Machine; connect_key: string }>(`/api/v1/machines/${id}/key`),
  removeMachine: async (id: string) => {
    await api.delete(`/api/v1/machines/${id}`);
  },

  updateListing: async (id: string, body: ListingUpdate) =>
    (await api.put<Machine>(`/api/v1/machines/${id}/listing`, body)).data,

  market: (params: {
    min_cores?: number; min_ram_gb?: number; gpu?: boolean; available_only?: boolean;
    capability?: string; max_rate?: number; rentable?: boolean; sort?: string;
  }) => get<MarketMachine[]>('/api/v1/marketplace/machines', params),
  marketMachine: (id: string) => get<MarketMachineDetail>(`/api/v1/marketplace/machines/${id}`),
  workloads: () => get<Workload[]>('/api/v1/marketplace/workloads'),

  jobs: () => get<Job[]>('/api/v1/jobs'),
  job: (id: string) => get<JobDetail>(`/api/v1/jobs/${id}`),
  quoteJob: (body: JobRequest) => post<Quote>('/api/v1/jobs/quote', body),
  submitJob: (body: JobRequest) => post<JobDetail>('/api/v1/jobs', body),
  cancelJob: (id: string) => post<JobDetail>(`/api/v1/jobs/${id}/cancel`),
  jobOutputs: (id: string) => get<OutputFile[]>(`/api/v1/jobs/${id}/outputs`),
  uploadAsset: async (file: File, onProgress?: (fraction: number) => void) => {
    const form = new FormData();
    form.append('file', file);
    return (
      await api.post<Asset>('/api/v1/assets', form, {
        timeout: 0,
        onUploadProgress: (e) => onProgress?.(e.total ? e.loaded / e.total : 0),
      })
    ).data;
  },

  rentals: () => get<Rental[]>('/api/v1/rentals'),
  rent: (machine_id: string, hours: number) => post<Rental>('/api/v1/rentals', { machine_id, hours }),
  endRental: (id: string) => post<Rental>(`/api/v1/rentals/${id}/end`),

  circles: () => get<Circle[]>('/api/v1/circles'),
  createCircle: (name: string) => post<Circle>('/api/v1/circles', { name }),
  joinCircle: (invite_code: string) => post<Circle>('/api/v1/circles/join', { invite_code }),
  rotateInvite: (id: string) => post<Circle>(`/api/v1/circles/${id}/invite`),
  leaveCircle: (id: string) => post<void>(`/api/v1/circles/${id}/leave`),

  credits: () => get<CreditSummary>('/api/v1/credits/summary'),
  transactions: (params: { type?: TxType; limit: number; offset: number }) =>
    get<TxPage>('/api/v1/credits/transactions', params),
  daily: (days = 14) => get<DailyCredits[]>('/api/v1/credits/daily', { days }),

  network: () => get<NetworkStats>('/api/v1/network/stats'),
  notifications: () => get<Notification[]>('/api/v1/notifications'),
  markNotificationsRead: () => post<void>('/api/v1/notifications/read'),

  settings: () => get<WorkerSettings>('/api/v1/settings'),
  saveSettings: async (body: WorkerSettings) => (await api.put<WorkerSettings>('/api/v1/settings', body)).data,
};
