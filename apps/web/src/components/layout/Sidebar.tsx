import {
  Activity,
  Coins,
  Cpu,
  Layers,
  LayoutDashboard,
  Settings,
  Store,
} from 'lucide-react';
import { cn } from '@/lib/utils';
import { useAppStore, type NavSection } from '@/store/useAppStore';

const NAV_ITEMS: { id: NavSection; label: string; icon: typeof LayoutDashboard }[] = [
  { id: 'overview', label: 'Overview', icon: LayoutDashboard },
  { id: 'compute', label: 'My Compute', icon: Cpu },
  { id: 'jobs', label: 'Jobs', icon: Layers },
  { id: 'marketplace', label: 'Marketplace', icon: Store },
  { id: 'points', label: 'Points', icon: Coins },
  { id: 'settings', label: 'Settings', icon: Settings },
];

export function Sidebar() {
  const { activeSection, setActiveSection, dashboard } = useAppStore();

  return (
    <aside className="hidden w-64 shrink-0 border-r border-slate-800/80 bg-[#080e1d]/95 px-4 py-6 lg:flex lg:flex-col lg:justify-between">
      <div className="space-y-8">
        <div className="flex items-center gap-3 px-2">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-blue-500 to-violet-600 shadow-lg shadow-blue-950/60">
            <Activity className="h-5 w-5 text-white" />
          </div>
          <div>
            <p className="text-base font-semibold tracking-tight text-white">LendR</p>
            <p className="text-[11px] uppercase tracking-wider text-slate-400">
              Compute Network
            </p>
          </div>
        </div>

        <nav aria-label="Primary Navigation" className="space-y-1">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active = activeSection === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => setActiveSection(item.id)}
                className={cn(
                  'flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition-all',
                  active
                    ? 'bg-gradient-to-r from-blue-600/20 to-violet-600/15 text-white ring-1 ring-blue-500/30'
                    : 'text-slate-400 hover:bg-slate-800/50 hover:text-slate-200',
                )}
              >
                <Icon className={cn('h-4 w-4', active ? 'text-blue-400' : 'text-slate-500')} />
                <span>{item.label}</span>
              </button>
            );
          })}
        </nav>
      </div>

      <div className="rounded-2xl border border-slate-800/90 bg-slate-900/50 p-4">
        <p className="text-xs font-semibold text-slate-200">LEND → EARN → BORROW</p>
        <p className="mt-1 text-xs leading-relaxed text-slate-400">
          {dashboard?.borrow_unlocked
            ? 'Peer borrowing unlocked! Spend LP on marketplace workloads.'
            : `Lifetime: ${dashboard?.lifetime_earned ?? 0} / ${dashboard?.borrow_unlock_threshold ?? 1000} LP to unlock borrowing.`}
        </p>
      </div>
    </aside>
  );
}
