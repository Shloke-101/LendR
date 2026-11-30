import { Activity, Bell, LogOut, RefreshCw, User } from 'lucide-react';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { useAppStore } from '@/store/useAppStore';

export function Topbar() {
  const {
    health,
    healthError,
    isCheckingHealth,
    refreshHealth,
    refreshAll,
    user,
    wsConnected,
    logout,
  } = useAppStore();

  const isHealthy = health?.status === 'ok';
  const statusLabel = isHealthy
    ? 'Network Online'
    : health
      ? 'API Online (Degraded Deps)'
      : 'API Offline';

  const statusTone = isHealthy ? 'success' : health ? 'warning' : 'danger';

  return (
    <header className="flex h-16 shrink-0 items-center justify-between border-b border-slate-800/80 bg-[#080e1d]/80 px-6 backdrop-blur-md">
      <div className="flex items-center gap-3 lg:hidden">
        <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-gradient-to-br from-blue-500 to-violet-600">
          <Activity className="h-4 w-4 text-white" />
        </div>
        <span className="font-semibold text-white">LendR</span>
      </div>

      <div className="hidden items-center gap-3 lg:flex">
        <span className="text-xs font-medium uppercase tracking-wider text-slate-500">
          Coordinator
        </span>
        <Badge tone={statusTone}>
          <span
            className={`h-1.5 w-1.5 rounded-full ${
              isHealthy ? 'bg-emerald-400' : health ? 'bg-amber-400' : 'bg-rose-400'
            }`}
          />
          {statusLabel}
        </Badge>
        {wsConnected && <Badge tone="accent">Live WS</Badge>}
        {healthError && (
          <span className="text-xs text-rose-400" title={healthError}>
            ({healthError})
          </span>
        )}
      </div>

      <div className="flex items-center gap-2">
        <Button
          variant="secondary"
          size="sm"
          onClick={() => {
            void refreshHealth();
            void refreshAll();
          }}
          disabled={isCheckingHealth}
        >
          <RefreshCw className={`h-3.5 w-3.5 ${isCheckingHealth ? 'animate-spin' : ''}`} />
          <span>Refresh</span>
        </Button>

        <button
          type="button"
          aria-label="Notifications"
          className="flex h-9 w-9 items-center justify-center rounded-xl border border-slate-800 bg-slate-900/70 text-slate-400 transition-colors hover:text-slate-100"
        >
          <Bell className="h-4 w-4" />
        </button>

        <div className="flex items-center gap-2 rounded-xl border border-slate-800 bg-slate-900/70 px-3 py-1.5">
          <User className="h-4 w-4 text-blue-400" />
          <span className="max-w-[160px] truncate text-xs font-medium text-slate-200">
            {user?.email || 'Authenticated'}
          </span>
        </div>

        {user && (
          <Button variant="ghost" size="sm" onClick={logout} aria-label="Sign out">
            <LogOut className="h-4 w-4" />
          </Button>
        )}
      </div>
    </header>
  );
}
