import axios from 'axios';

export const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000';
export const WS_BASE_URL =
  import.meta.env.VITE_WS_BASE_URL || API_BASE_URL.replace(/^http/, 'ws');

export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: 10000,
});

apiClient.interceptors.request.use((config) => {
  const token = localStorage.getItem('lendr_token');
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

export interface DependencyHealth {
  status: 'ok' | 'error' | string;
  detail?: string;
}

export interface HealthResponse {
  status: 'ok' | 'degraded' | string;
  service: string;
  environment: string;
  timestamp: string;
  dependencies: {
    postgres: DependencyHealth;
    redis: DependencyHealth;
  };
}

export interface UserProfile {
  id: string;
  email: string;
  created_at: string;
}

export interface AuthResponse {
  access_token: string;
  token_type: string;
  user: UserProfile;
}

export interface WorkerNode {
  id: string;
  user_id: string;
  device_name: string;
  operating_system: string;
  cpu_model: string;
  cpu_cores: number;
  total_ram: number;
  available_ram: number;
  cpu_usage: number;
  ram_usage: number;
  gpu_info: string | null;
  status: string;
  is_lending: boolean;
  current_workload: string | null;
  last_heartbeat: string | null;
  created_at: string;
}

export interface TaskItem {
  id: string;
  job_id: string;
  task_index: number;
  assigned_node_id: string | null;
  status: string;
  input_data: Record<string, unknown>;
  output_data: Record<string, unknown> | null;
  retry_count: number;
  error_message: string | null;
  created_at: string;
  completed_at: string | null;
}

export interface JobItem {
  id: string;
  user_id: string;
  workload_type: string;
  execution_mode: string;
  status: string;
  total_tasks: number;
  completed_tasks: number;
  input_params: Record<string, unknown>;
  result_data: Record<string, unknown> | null;
  error_message: string | null;
  lp_cost: number;
  lp_reward_per_task: number;
  created_at: string;
  completed_at: string | null;
  assigned_devices: string[];
  tasks?: TaskItem[];
}

export interface MarketplaceWorkload {
  workload_type: 'parallel_sum_squares' | 'cpu_benchmark' | 'batch_numerical';
  title: string;
  description: string;
  estimated_lp_cost: number;
  demo_lp_reward_per_task: number;
  default_params: Record<string, number>;
  verification_method: string;
}

export interface PointsBalance {
  spendable_balance: number;
  lifetime_earned: number;
  lifetime_spent: number;
  reserved_balance: number;
  borrow_unlocked: boolean;
  borrow_unlock_threshold: number;
  progress_percent: number;
}

export interface PointsTransaction {
  id: string;
  user_id: string;
  job_id: string | null;
  task_id: string | null;
  transaction_type: string;
  amount: number;
  idempotency_key: string;
  description: string;
  created_at: string;
}

export interface UserSettingsData {
  user_id?: string;
  max_cpu_percent: number;
  max_ram_percent: number;
  idle_only_mode: boolean;
  start_automatically: boolean;
  battery_restrictions: boolean;
  temperature_restrictions: boolean;
  updated_at?: string;
}

export interface DashboardSummary {
  spendable_balance: number;
  lifetime_earned: number;
  lifetime_spent: number;
  reserved_balance: number;
  borrow_unlocked: boolean;
  borrow_unlock_threshold: number;
  connected_devices: number;
  total_devices: number;
  total_compute_tasks: number;
  active_jobs: number;
  completed_jobs: number;
  demo_reward_rate_per_task: number;
  activity_series: { label: string; lp_earned: number; tasks_completed: number }[];
  recent_activity: {
    id: string;
    type: string;
    amount: number;
    description: string;
    created_at: string;
  }[];
}

export async function fetchHealth(): Promise<HealthResponse> {
  const { data } = await apiClient.get<HealthResponse>('/health');
  return data;
}

export async function registerUser(email: string, password: string): Promise<AuthResponse> {
  const { data } = await apiClient.post<AuthResponse>('/api/v1/auth/register', {
    email,
    password,
  });
  return data;
}

export async function loginUser(email: string, password: string): Promise<AuthResponse> {
  const { data } = await apiClient.post<AuthResponse>('/api/v1/auth/login', {
    email,
    password,
  });
  return data;
}

export async function fetchMe(): Promise<UserProfile> {
  const { data } = await apiClient.get<UserProfile>('/api/v1/users/me');
  return data;
}

export async function fetchMyNodes(): Promise<WorkerNode[]> {
  const { data } = await apiClient.get<WorkerNode[]>('/api/v1/nodes/me');
  return data;
}

export async function fetchNetworkNodes(): Promise<WorkerNode[]> {
  const { data } = await apiClient.get<WorkerNode[]>('/api/v1/nodes');
  return data;
}

export async function toggleNodeLending(
  nodeId: string,
  isLending: boolean,
): Promise<WorkerNode> {
  const { data } = await apiClient.post<WorkerNode>(`/api/v1/nodes/${nodeId}/lending`, {
    is_lending: isLending,
  });
  return data;
}

export async function fetchJobs(): Promise<JobItem[]> {
  const { data } = await apiClient.get<JobItem[]>('/api/v1/jobs');
  return data;
}

export async function fetchJobDetail(jobId: string): Promise<JobItem> {
  const { data } = await apiClient.get<JobItem>(`/api/v1/jobs/${jobId}`);
  return data;
}

export async function createJob(payload: {
  workload_type: string;
  execution_mode: string;
  input_params: Record<string, number>;
}): Promise<JobItem> {
  const { data } = await apiClient.post<JobItem>('/api/v1/jobs', payload);
  return data;
}

export async function cancelJob(jobId: string): Promise<JobItem> {
  const { data } = await apiClient.post<JobItem>(`/api/v1/jobs/${jobId}/cancel`);
  return data;
}

export async function fetchMarketplaceWorkloads(): Promise<MarketplaceWorkload[]> {
  const { data } = await apiClient.get<MarketplaceWorkload[]>(
    '/api/v1/marketplace/workloads',
  );
  return data;
}

export async function fetchPointsBalance(): Promise<PointsBalance> {
  const { data } = await apiClient.get<PointsBalance>('/api/v1/points/balance');
  return data;
}

export async function fetchPointsHistory(): Promise<PointsTransaction[]> {
  const { data } = await apiClient.get<PointsTransaction[]>('/api/v1/points/history');
  return data;
}

export async function fetchSettings(): Promise<UserSettingsData> {
  const { data } = await apiClient.get<UserSettingsData>('/api/v1/settings');
  return data;
}

export async function updateSettings(
  payload: UserSettingsData,
): Promise<UserSettingsData> {
  const { data } = await apiClient.put<UserSettingsData>('/api/v1/settings', payload);
  return data;
}

export async function fetchDashboardSummary(): Promise<DashboardSummary> {
  const { data } = await apiClient.get<DashboardSummary>('/api/v1/dashboard/summary');
  return data;
}
