import { useEffect, useRef, useState } from 'react';
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import {
  Bell,
  Clock,
  Coins,
  Cpu,
  LayoutGrid,
  ListChecks,
  LogOut,
  Menu,
  Plus,
  Settings,
  Store,
  User as UserIcon,
  Users,
  X,
} from 'lucide-react';
import { endpoints, type Notification } from '@/lib/api';
import { ago, credits } from '@/lib/format';
import { useSession } from '@/lib/store';
import { useApi } from '@/hooks/useApi';
import { cn } from '@/lib/utils';

type NavItem = { to: string; label: string; icon: typeof Cpu; end?: boolean };
const NAV_GROUPS: { title?: string; items: NavItem[] }[] = [
  { items: [{ to: '/', label: 'Overview', icon: LayoutGrid, end: true }] },
  {
    title: 'Use compute',
    items: [
      { to: '/marketplace', label: 'Compute Marketplace', icon: Store },
      { to: '/jobs', label: 'My Jobs', icon: ListChecks },
      { to: '/rentals', label: 'Rentals', icon: Clock },
    ],
  },
  {
    title: 'Share compute',
    items: [
      { to: '/machines', label: 'My Machines', icon: Cpu },
      { to: '/circles', label: 'Circles', icon: Users },
    ],
  },
  {
    title: 'Account',
    items: [
      { to: '/credits', label: 'Credits', icon: Coins },
      { to: '/settings', label: 'Settings', icon: Settings },
    ],
  },
];
const NAV = NAV_GROUPS.flatMap((g) => g.items);

function titleFor(path: string): string {
  if (path === '/') return 'Overview';
  if (path.startsWith('/jobs/new')) return 'New job';
  const match = NAV.find((n) => n.to !== '/' && path.startsWith(n.to));
  return match?.label ?? 'LendR';
}

export function Logo({ className }: { className?: string }) {
  return (
    <div className={cn('flex items-center gap-2', className)}>
      <svg width="20" height="20" viewBox="0 0 24 24" fill="none" aria-hidden className="text-accent">
        <rect x="2" y="2" width="9" height="9" rx="1.5" fill="currentColor" />
        <rect x="13" y="13" width="9" height="9" rx="1.5" fill="currentColor" opacity="0.4" />
        <rect x="13.5" y="2.5" width="8" height="8" rx="1.5" stroke="currentColor" strokeOpacity="0.55" />
        <rect x="2.5" y="13.5" width="8" height="8" rx="1.5" stroke="currentColor" strokeOpacity="0.55" />
      </svg>
      <span className="text-[15px] font-semibold tracking-tight">LendR</span>
    </div>
  );
}

function Sidebar({ onNavigate }: { onNavigate?: () => void }) {
  const profile = useSession((s) => s.profile);
  return (
    <div className="flex h-full flex-col">
      <div className="flex h-14 items-center px-4">
        <Logo />
      </div>
      <div className="px-3 pb-1">
        <Link
          to="/jobs/new"
          onClick={onNavigate}
          className="flex h-9 items-center justify-center gap-2 rounded-md bg-accent text-sm font-medium text-on-accent transition-colors hover:bg-accent-strong"
        >
          <Plus className="h-4 w-4" /> New job
        </Link>
      </div>
      <nav className="flex-1 space-y-4 overflow-y-auto px-2 py-3">
        {NAV_GROUPS.map((group, gi) => (
          <div key={gi} className="space-y-0.5">
            {group.title && <p className="px-2.5 pb-1 text-[11px] font-semibold uppercase tracking-wider text-muted/70">{group.title}</p>}
            {group.items.map(({ to, label, icon: Icon, end }) => (
              <NavLink
                key={to}
                to={to}
                end={end}
                onClick={onNavigate}
                className={({ isActive }) =>
                  cn(
                    'flex items-center gap-2.5 rounded-md px-2.5 py-2 text-sm transition-colors',
                    isActive ? 'bg-card text-fg' : 'text-muted hover:bg-card/60 hover:text-fg',
                  )
                }
              >
                <Icon className="h-4 w-4" />
                {label}
              </NavLink>
            ))}
          </div>
        ))}
      </nav>
      {profile && (
        <div className="m-2 rounded-md border border-line bg-card/50 p-3">
          <p className="text-xs text-muted">Available credits</p>
          <p className="text-lg font-semibold tabular-nums">{credits(profile.available_credits)}</p>
          <p className="mt-1 text-xs text-muted">
            {profile.borrow_unlocked
              ? 'Borrowing unlocked'
              : `${credits(Math.max(0, profile.unlock_threshold - profile.lifetime_earned))} to unlock borrowing`}
          </p>
        </div>
      )}
    </div>
  );
}

function useClickOutside(ref: React.RefObject<HTMLElement>, onOutside: () => void, active: boolean) {
  useEffect(() => {
    if (!active) return;
    const handler = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) onOutside();
    };
    document.addEventListener('mousedown', handler);
    return () => document.removeEventListener('mousedown', handler);
  }, [ref, onOutside, active]);
}

function NetworkStatus() {
  const { liveConnected, apiHealthy } = useSession();
  const { data } = useApi(endpoints.network);
  const ok = apiHealthy !== false && liveConnected;
  return (
    <div className="hidden items-center gap-2 rounded-md border border-line px-2.5 py-1 text-xs text-muted sm:flex" title={ok ? 'Connected to LendR live updates' : 'Reconnecting to LendR…'}>
      <span className={cn('h-1.5 w-1.5 rounded-full', ok ? 'bg-success' : 'bg-warning')} />
      {ok ? (data ? `${data.connected_machines} machine${data.connected_machines === 1 ? '' : 's'} online` : 'Connected') : 'Reconnecting…'}
    </div>
  );
}

function Notifications() {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const navigate = useNavigate();
  const { data, setData } = useApi(endpoints.notifications);
  useClickOutside(ref, () => setOpen(false), open);
  const unread = (data ?? []).filter((n) => !n.read).length;

  const toggle = async () => {
    const next = !open;
    setOpen(next);
    if (next && unread > 0) {
      try {
        await endpoints.markNotificationsRead();
        setData((data ?? []).map((n) => ({ ...n, read: true })));
      } catch {
        /* non-critical */
      }
    }
  };
  const go = (n: Notification) => {
    setOpen(false);
    if (n.link) navigate(n.link);
  };

  return (
    <div className="relative" ref={ref}>
      <button onClick={toggle} className="relative rounded-md p-2 text-muted hover:bg-card hover:text-fg" aria-label="Notifications">
        <Bell className="h-4 w-4" />
        {unread > 0 && <span className="absolute right-1.5 top-1.5 h-2 w-2 rounded-full bg-accent" />}
      </button>
      {open && (
        <div className="absolute right-0 z-40 mt-2 w-80 max-w-[calc(100vw-2rem)] overflow-hidden rounded-lg border border-line bg-panel shadow-2xl">
          <div className="border-b border-line px-4 py-2.5 text-sm font-semibold">Notifications</div>
          <div className="max-h-96 overflow-y-auto">
            {!data || data.length === 0 ? (
              <p className="px-4 py-8 text-center text-sm text-muted">No notifications yet.</p>
            ) : (
              data.map((n) => (
                <button key={n.id} onClick={() => go(n)} className="block w-full border-b border-line/60 px-4 py-3 text-left last:border-0 hover:bg-card">
                  <div className="flex items-center justify-between gap-2">
                    <p className="text-sm font-medium text-fg">{n.title}</p>
                    <span className="shrink-0 text-[11px] text-muted">{ago(n.created_at)}</span>
                  </div>
                  {n.body && <p className="mt-0.5 text-xs text-muted">{n.body}</p>}
                </button>
              ))
            )}
          </div>
        </div>
      )}
    </div>
  );
}

function ProfileMenu() {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const { profile, signOut } = useSession();
  const navigate = useNavigate();
  useClickOutside(ref, () => setOpen(false), open);
  if (!profile) return null;
  const initials = profile.full_name
    .split(' ')
    .map((p) => p[0])
    .slice(0, 2)
    .join('')
    .toUpperCase();
  return (
    <div className="relative" ref={ref}>
      <button onClick={() => setOpen(!open)} className="flex h-8 w-8 items-center justify-center rounded-full border border-line bg-card text-xs font-semibold" aria-label="Profile menu">
        {initials}
      </button>
      {open && (
        <div className="absolute right-0 z-40 mt-2 w-60 overflow-hidden rounded-lg border border-line bg-panel shadow-2xl">
          <div className="border-b border-line px-4 py-3">
            <p className="truncate text-sm font-medium">{profile.full_name}</p>
            <p className="truncate text-xs text-muted">{profile.email}</p>
          </div>
          <Link to="/settings" onClick={() => setOpen(false)} className="flex items-center gap-2 px-4 py-2.5 text-sm text-muted hover:bg-card hover:text-fg">
            <UserIcon className="h-4 w-4" /> Profile & settings
          </Link>
          <button
            onClick={() => {
              signOut();
              navigate('/');
            }}
            className="flex w-full items-center gap-2 px-4 py-2.5 text-sm text-muted hover:bg-card hover:text-fg"
          >
            <LogOut className="h-4 w-4" /> Log out
          </button>
        </div>
      )}
    </div>
  );
}

export function AppLayout() {
  const location = useLocation();
  const [mobileOpen, setMobileOpen] = useState(false);
  useEffect(() => setMobileOpen(false), [location.pathname]);

  return (
    <div className="flex min-h-screen bg-bg">
      <aside className="sticky top-0 hidden h-screen w-60 shrink-0 border-r border-line bg-panel lg:block">
        <Sidebar />
      </aside>
      {mobileOpen && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div className="absolute inset-0 bg-black/60" onClick={() => setMobileOpen(false)} />
          <aside className="absolute left-0 top-0 h-full w-64 border-r border-line bg-panel">
            <button className="absolute right-3 top-4 text-muted" onClick={() => setMobileOpen(false)} aria-label="Close menu">
              <X className="h-4 w-4" />
            </button>
            <Sidebar onNavigate={() => setMobileOpen(false)} />
          </aside>
        </div>
      )}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-14 items-center gap-3 border-b border-line bg-bg px-4 sm:px-6">
          <button className="rounded-md p-1.5 text-muted hover:bg-card lg:hidden" onClick={() => setMobileOpen(true)} aria-label="Open menu">
            <Menu className="h-5 w-5" />
          </button>
          <h1 className="truncate text-sm font-medium">{titleFor(location.pathname)}</h1>
          <div className="ml-auto flex items-center gap-2">
            <NetworkStatus />
            <Notifications />
            <ProfileMenu />
          </div>
        </header>
        <main className="flex-1 px-4 py-6 sm:px-6 lg:px-8">
          <div className="mx-auto max-w-6xl">
            <Outlet />
          </div>
        </main>
      </div>
    </div>
  );
}
