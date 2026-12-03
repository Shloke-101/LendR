import { create } from 'zustand';
import { endpoints, TOKEN_KEY, wsUrl, type Health, type Profile } from '@/lib/api';

interface SessionState {
  token: string | null;
  profile: Profile | null;
  restoring: boolean;
  /** Bumped whenever the backend reports a change; data hooks refetch on it. */
  version: number;
  liveConnected: boolean;
  apiHealthy: boolean | null;

  signIn: (token: string) => Promise<void>;
  signOut: () => void;
  restore: () => Promise<void>;
  refreshProfile: () => Promise<void>;
  bump: () => void;
  connectLive: () => () => void;
  checkHealth: () => Promise<void>;
}

export const useSession = create<SessionState>((set, get) => ({
  token: localStorage.getItem(TOKEN_KEY),
  profile: null,
  restoring: Boolean(localStorage.getItem(TOKEN_KEY)),
  version: 0,
  liveConnected: false,
  apiHealthy: null,

  signIn: async (token) => {
    localStorage.setItem(TOKEN_KEY, token);
    set({ token });
    const profile = await endpoints.me();
    set({ profile });
  },

  signOut: () => {
    localStorage.removeItem(TOKEN_KEY);
    set({ token: null, profile: null, liveConnected: false });
  },

  restore: async () => {
    if (!get().token) {
      set({ restoring: false });
      return;
    }
    try {
      set({ profile: await endpoints.me() });
    } catch {
      localStorage.removeItem(TOKEN_KEY);
      set({ token: null, profile: null });
    } finally {
      set({ restoring: false });
    }
  },

  refreshProfile: async () => {
    try {
      set({ profile: await endpoints.me() });
    } catch {
      /* keep last known profile */
    }
  },

  bump: () => set((s) => ({ version: s.version + 1 })),

  checkHealth: async () => {
    try {
      const h = await endpoints.health();
      set({ apiHealthy: h.status === 'ok' });
    } catch (err) {
      // "degraded" (503) with PostgreSQL up means only Redis is down; the API keeps
      // working with in-process rate limiting, so the dashboard is still usable.
      const body = (err as { response?: { data?: Health } }).response?.data;
      set({ apiHealthy: body?.dependencies?.postgres?.status === 'ok' });
    }
  },

  connectLive: () => {
    const token = get().token;
    if (!token || typeof WebSocket === 'undefined') return () => {};
    let closed = false;
    let socket: WebSocket | null = null;
    let retry: number | undefined;
    let debounce: number | undefined;
    let delay = 1000;

    // Events arrive in bursts (heartbeats, task completions across the network).
    // Coalesce them and refresh at most once every MIN_GAP ms so a busy network
    // never floods the API.
    const MIN_GAP = 2500;
    let lastRefresh = 0;
    const schedule = () => {
      if (debounce !== undefined) return;
      const wait = Math.max(300, lastRefresh + MIN_GAP - Date.now());
      debounce = window.setTimeout(() => {
        debounce = undefined;
        lastRefresh = Date.now();
        if (!closed) {
          get().bump();
          void get().refreshProfile();
        }
      }, wait);
    };

    const open = () => {
      if (closed) return;
      // Authenticate in the first message, never in the URL (URLs end up in logs).
      socket = new WebSocket(wsUrl('/ws/ui'));
      const ws = socket;
      socket.onopen = () => ws.send(JSON.stringify({ type: 'auth', token }));
      socket.onmessage = (event) => {
        try {
          if (JSON.parse(String(event.data))?.type === 'auth_ok') {
            delay = 1000;
            set({ liveConnected: true });
            return;
          }
        } catch {
          /* not JSON: treat as a change notification */
        }
        schedule();
      };
      socket.onclose = () => {
        if (closed) return;
        set({ liveConnected: false });
        retry = window.setTimeout(open, delay);
        delay = Math.min(15000, delay * 2);
      };
    };
    open();

    // Safety net: heartbeats and "last seen" times change without events.
    const poll = window.setInterval(() => {
      if (!closed) {
        get().bump();
        void get().checkHealth();
      }
    }, 10000);

    return () => {
      closed = true;
      window.clearInterval(poll);
      window.clearTimeout(retry);
      window.clearTimeout(debounce);
      socket?.close();
    };
  },
}));

// ------------------------------------------------------------------ toasts
export interface Toast {
  id: number;
  kind: 'success' | 'error' | 'info';
  message: string;
}

interface ToastState {
  toasts: Toast[];
  push: (kind: Toast['kind'], message: string) => void;
  dismiss: (id: number) => void;
}

let toastId = 0;
export const useToasts = create<ToastState>((set, get) => ({
  toasts: [],
  push: (kind, message) => {
    const id = ++toastId;
    set({ toasts: [...get().toasts, { id, kind, message }].slice(-4) });
    window.setTimeout(() => get().dismiss(id), kind === 'error' ? 6000 : 3500);
  },
  dismiss: (id) => set({ toasts: get().toasts.filter((t) => t.id !== id) }),
}));

export const toast = {
  success: (m: string) => useToasts.getState().push('success', m),
  error: (m: string) => useToasts.getState().push('error', m),
  info: (m: string) => useToasts.getState().push('info', m),
};
