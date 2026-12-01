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
}

export interface MarketMachineDetail extends MarketMachine {
  listed: boolean;
  member_since: string;
}

export type WorkloadType = 'parallel_sum_squares' | 'cpu_benchmark' | 'batch_numerical';

export interface Workload {
  workload_type: WorkloadType;
  title: string;
  description: string;
  default_params: Record<string, number>;
  verification_method: string;
  credits_per_task: number;
  default_cost: number;
}

export interface Task {
  id: string;
  task_index: number;
  status: string;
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
  workload_type: WorkloadType;
  workload_title: string;
  status: JobStatus;
  total_tasks: number;
  completed_tasks: number;
  input_params: Record<string, number>;
  result_data: Record<string, unknown> | null;
  error_message: string | null;
  credit_cost: number;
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

  market: (params: { min_cores?: number; min_ram_gb?: number; gpu?: boolean; available_only?: boolean }) =>
    get<MarketMachine[]>('/api/v1/marketplace/machines', params),
  marketMachine: (id: string) => get<MarketMachineDetail>(`/api/v1/marketplace/machines/${id}`),
  workloads: () => get<Workload[]>('/api/v1/marketplace/workloads'),

  jobs: () => get<Job[]>('/api/v1/jobs'),
  job: (id: string) => get<JobDetail>(`/api/v1/jobs/${id}`),
  submitJob: (body: { workload_type: WorkloadType; input_params: Record<string, number>; target_machine_id?: string }) =>
    post<JobDetail>('/api/v1/jobs', body),
  cancelJob: (id: string) => post<JobDetail>(`/api/v1/jobs/${id}/cancel`),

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
