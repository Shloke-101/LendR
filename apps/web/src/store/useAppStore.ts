import { create } from 'zustand';
import {
  fetchDashboardSummary,
  fetchHealth,
  fetchJobs,
  fetchMarketplaceWorkloads,
  fetchMe,
  fetchMyNodes,
  fetchNetworkNodes,
  fetchPointsBalance,
  fetchPointsHistory,
  fetchSettings,
  WS_BASE_URL,
  type DashboardSummary,
  type HealthResponse,
  type JobItem,
  type MarketplaceWorkload,
  type PointsBalance,
  type PointsTransaction,
  type UserProfile,
  type UserSettingsData,
  type WorkerNode,
} from '@/lib/api';

export type NavSection =
  | 'overview'
  | 'compute'
  | 'jobs'
  | 'marketplace'
  | 'points'
  | 'settings';

interface AppState {
  activeSection: NavSection;
  setActiveSection: (section: NavSection) => void;

  token: string | null;
  user: UserProfile | null;
  setSession: (token: string, user: UserProfile) => void;
  logout: () => void;
  restoreSession: () => Promise<void>;

  health: HealthResponse | null;
  healthError: string | null;
  isCheckingHealth: boolean;
  refreshHealth: () => Promise<void>;

  dashboard: DashboardSummary | null;
  myNodes: WorkerNode[];
  networkNodes: WorkerNode[];
  jobs: JobItem[];
  workloads: MarketplaceWorkload[];
  pointsBalance: PointsBalance | null;
  pointsHistory: PointsTransaction[];
  settings: UserSettingsData | null;
  wsConnected: boolean;

  refreshAll: () => Promise<void>;
  connectLiveUpdates: () => () => void;
}

export const useAppStore = create<AppState>((set, get) => ({
  activeSection: 'overview',
  setActiveSection: (section) => set({ activeSection: section }),

  token: localStorage.getItem('lendr_token'),
  user: null,

  setSession: (token, user) => {
    localStorage.setItem('lendr_token', token);
    set({ token, user });
    void get().refreshAll();
  },

  logout: () => {
    localStorage.removeItem('lendr_token');
    set({
      token: null,
      user: null,
      dashboard: null,
      myNodes: [],
      networkNodes: [],
      jobs: [],
      pointsBalance: null,
      pointsHistory: [],
      settings: null,
      wsConnected: false,
    });
  },

  restoreSession: async () => {
    const token = localStorage.getItem('lendr_token');
    if (!token) return;
    try {
      const user = await fetchMe();
      set({ token, user });
      await get().refreshAll();
    } catch {
      localStorage.removeItem('lendr_token');
      set({ token: null, user: null });
    }
  },

  health: null,
  healthError: null,
  isCheckingHealth: false,
  refreshHealth: async () => {
    set({ isCheckingHealth: true });
    try {
      const data = await fetchHealth();
      set({ health: data, healthError: null, isCheckingHealth: false });
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Unable to reach LendR API';
      set({ health: null, healthError: message, isCheckingHealth: false });
    }
  },

  dashboard: null,
  myNodes: [],
  networkNodes: [],
  jobs: [],
  workloads: [],
  pointsBalance: null,
  pointsHistory: [],
  settings: null,
  wsConnected: false,

  refreshAll: async () => {
    const token = get().token;
    if (!token) return;
    const [
      dashRes,
      myNodesRes,
      netNodesRes,
      jobsRes,
      workloadsRes,
      balRes,
      histRes,
      settingsRes,
    ] = await Promise.allSettled([
      fetchDashboardSummary(),
      fetchMyNodes(),
      fetchNetworkNodes(),
      fetchJobs(),
      fetchMarketplaceWorkloads(),
      fetchPointsBalance(),
      fetchPointsHistory(),
      fetchSettings(),
    ]);

    set({
      dashboard: dashRes.status === 'fulfilled' ? dashRes.value : get().dashboard,
      myNodes: myNodesRes.status === 'fulfilled' ? myNodesRes.value : get().myNodes,
      networkNodes:
        netNodesRes.status === 'fulfilled' ? netNodesRes.value : get().networkNodes,
      jobs: jobsRes.status === 'fulfilled' ? jobsRes.value : get().jobs,
      workloads: workloadsRes.status === 'fulfilled' ? workloadsRes.value : get().workloads,
      pointsBalance: balRes.status === 'fulfilled' ? balRes.value : get().pointsBalance,
      pointsHistory: histRes.status === 'fulfilled' ? histRes.value : get().pointsHistory,
      settings: settingsRes.status === 'fulfilled' ? settingsRes.value : get().settings,
    });
  },

  connectLiveUpdates: () => {
    const token = get().token;
    if (!token || typeof WebSocket === 'undefined') {
      return () => {};
    }
    let closed = false;
    let socket: WebSocket | null = null;
    let reconnectTimer: number | undefined;
    let refreshTimer: number | undefined;
    let reconnectDelay = 1000;

    // Live events arrive in bursts (job, node, points per task). Coalesce them into
    // one refresh so the dashboard doesn't hammer the API / trip the rate limiter.
    const scheduleRefresh = () => {
      if (closed || refreshTimer !== undefined) return;
      refreshTimer = window.setTimeout(() => {
        refreshTimer = undefined;
        if (!closed && get().token) void get().refreshAll();
      }, 400);
    };

    const connect = () => {
      if (closed) return;
      try {
        socket = new WebSocket(`${WS_BASE_URL}/ws/ui?token=${encodeURIComponent(token)}`);
      } catch {
        set({ wsConnected: false });
        return;
      }
      socket.onopen = () => {
        reconnectDelay = 1000;
        if (!closed) set({ wsConnected: true });
        scheduleRefresh();
      };
      socket.onmessage = scheduleRefresh;
      socket.onclose = () => {
        if (closed) return;
        set({ wsConnected: false });
        reconnectTimer = window.setTimeout(connect, reconnectDelay);
        reconnectDelay = Math.min(15000, reconnectDelay * 2);
      };
    };
    connect();

    // Safety-net poll (live updates normally drive refreshes).
    const interval = window.setInterval(() => {
      if (!closed && get().token) {
        void get().refreshAll();
      }
    }, 15000);

    return () => {
      closed = true;
      window.clearInterval(interval);
      window.clearTimeout(reconnectTimer);
      window.clearTimeout(refreshTimer);
      socket?.close();
    };
  },
}));
