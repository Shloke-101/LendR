import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import {
  Bell,
  BookOpen,
  ChevronRight,
  Clock,
  Coins,
  Cpu,
  LayoutGrid,
  ListChecks,
  LogOut,
  Menu,
  Plus,
  Search,
  Settings,
  Store,
  User as UserIcon,
  Users,
  X,
} from 'lucide-react';
import { endpoints, type Notification } from '@/lib/api';
import { ago, WORKLOAD_LABEL } from '@/lib/format';
import { SITE } from '@/lib/site';
import { useSession } from '@/lib/store';
import { useApi } from '@/hooks/useApi';
import { cn } from '@/lib/utils';
import { AnimatedNumber, Progress } from '@/components/ui';
import { CommandPalette, type Command } from './CommandPalette';

type NavItem = { to: string; label: string; icon: typeof Cpu; end?: boolean };
const NAV_GROUPS: { title?: string; items: NavItem[] }[] = [
  { items: [{ to: '/', label: 'Overview', icon: LayoutGrid, end: true }] },
  {
    title: 'Borrow',
    items: [
      { to: '/marketplace', label: 'Marketplace', icon: Store },
      { to: '/jobs', label: 'My Jobs', icon: ListChecks },
      { to: '/rentals', label: 'Rentals', icon: Clock },
    ],
  },
  {
    title: 'Share',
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

function crumbsFor(path: string): string[] {
  if (path === '/') return ['Overview'];
  if (path.startsWith('/jobs/new')) return ['Borrow', 'My Jobs', 'New job'];
  for (const g of NAV_GROUPS) {
    const item = g.items.find((n) => n.to !== '/' && path.startsWith(n.to));
    if (item) {
      const base = g.title ? [g.title, item.label] : [item.label];
      return path.length > item.to.length + 1 ? [...base, 'Details'] : base;
    }
  }
  return ['Not found'];
}

/** The LendR mark: a 2×2 grid of nodes, one of them open (idle capacity waiting to be lent). */
export function LogoMark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" className={cn('h-6 w-6', className)} aria-hidden>
      <rect width="32" height="32" rx="7" fill="rgb(var(--color-fg))" />
      <rect x="8" y="8" width="7" height="7" rx="1.5" fill="rgb(var(--color-bg))" />
      <rect x="8" y="17" width="7" height="7" rx="1.5" fill="rgb(var(--color-bg))" />
      <rect x="17" y="17" width="7" height="7" rx="1.5" fill="rgb(var(--color-bg))" />
      <rect x="17.75" y="8.75" width="5.5" height="5.5" rx="1" fill="none" stroke="rgb(var(--color-bg))" strokeWidth="1.5" />
    </svg>
  );
}

export function Logo({ className }: { className?: string }) {
  return (
    <span className={cn('inline-flex items-center gap-2', className)}>
      <LogoMark />
      <span className="text-[15px] font-semibold tracking-tight">{SITE.name}</span>
    </span>
  );
}

function Sidebar({ onNavigate }: { onNavigate?: () => void }) {
  const profile = useSession((s) => s.profile);
  const remaining = profile ? Math.max(0, profile.unlock_threshold - profile.lifetime_earned) : 0;
  return (
    <div className="flex h-full flex-col">
      <div className="flex h-14 items-center justify-between px-4">
        <Link to="/" onClick={onNavigate} className="rounded-md">
          <Logo />
        </Link>
        <span className="rounded border border-line px-1.5 py-px font-mono text-2xs text-subtle">v{SITE.version}</span>
      </div>
      <div className="px-3 pb-2 pt-1">
        <Link
          to="/jobs/new"
          onClick={onNavigate}
          className="flex h-8 items-center justify-center gap-1.5 rounded-md bg-accent text-sm font-medium text-on-accent shadow-[0_1px_0_0_rgb(255_255_255/0.25)_inset] transition-[background-color,transform] duration-fast hover:bg-accent-strong active:scale-[0.98]"
        >
          <Plus className="h-4 w-4" /> New job
        </Link>
      </div>
      <nav className="flex-1 space-y-5 overflow-y-auto px-2 py-3" aria-label="Main">
        {NAV_GROUPS.map((group, gi) => (
          <div key={gi} className="space-y-px">
            {group.title && <p className="eyebrow px-2.5 pb-1.5">{group.title}</p>}
            {group.items.map(({ to, label, icon: Icon, end }) => (
              <NavLink
                key={to}
                to={to}
                end={end}
                onClick={onNavigate}
                className={({ isActive }) =>
                  cn(
                    'group relative flex h-8 items-center gap-2.5 rounded-md px-2.5 text-sm transition-colors duration-fast',
                    isActive ? 'bg-card-hover text-fg' : 'text-muted hover:bg-card hover:text-fg',
                  )
                }
              >
                {({ isActive }) => (
                  <>
                    <span
                      aria-hidden
                      className={cn(
                        'absolute -left-2 top-1/2 h-4 w-[2px] -translate-y-1/2 rounded-r bg-fg transition-[opacity,transform] duration-base ease-out',
                        isActive ? 'scale-y-100 opacity-100' : 'scale-y-0 opacity-0',
                      )}
                    />
                    <Icon className={cn('h-4 w-4 transition-colors duration-fast', isActive ? 'text-fg' : 'text-subtle group-hover:text-muted')} />
                    {label}
                  </>
                )}
              </NavLink>
            ))}
          </div>
        ))}
      </nav>
      {profile && (
        <Link to="/credits" onClick={onNavigate} className="mx-3 mb-3 block rounded-lg border border-line bg-panel p-3 transition-colors duration-fast hover:border-line-strong">
          <div className="flex items-baseline justify-between">
            <span className="text-xs text-muted">Balance</span>
            <span className="text-2xs text-subtle">credits</span>
          </div>
          <p className="mt-1 text-lg font-semibold tracking-tight tabular-nums">
            <AnimatedNumber value={profile.available_credits} />
          </p>
          {!profile.borrow_unlocked && (
            <>
              <Progress value={(profile.lifetime_earned / Math.max(1, profile.unlock_threshold)) * 100} className="mt-2 h-1" />
              <p className="mt-1.5 text-2xs text-subtle">{remaining.toLocaleString('en-US')} more to unlock borrowing</p>
            </>
          )}
        </Link>
      )}
      <div className="border-t border-line px-4 py-3 text-2xs leading-relaxed text-subtle">
        Built by{' '}
        <a href={SITE.authorUrl} target="_blank" rel="noreferrer" className="text-muted transition-colors duration-fast hover:text-fg">
          {SITE.author}
        </a>{' '}
        · student project
      </div>
    </div>
  );
}

function useClickOutside(ref: React.RefObject<HTMLElement>, onOutside: () => void, active: boolean) {
  useEffect(() => {
    if (!active) return;
    const handler = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) onOutside();
    };
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onOutside();
    document.addEventListener('mousedown', handler);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', handler);
      document.removeEventListener('keydown', onKey);
    };
  }, [ref, onOutside, active]);
}

function NetworkStatus() {
  const { liveConnected, apiHealthy } = useSession();
  const { data } = useApi(endpoints.network);
  const ok = apiHealthy !== false && liveConnected;
  return (
    <div
      className="hidden h-8 items-center gap-2 rounded-md border border-line px-2.5 text-xs text-muted md:flex"
      title={ok ? 'Connected to LendR live updates' : 'Reconnecting to LendR…'}
    >
      <span className={cn('live-dot !h-1.5 !w-1.5', ok ? 'text-success' : 'text-warning')} />
      {ok ? (data ? `${data.connected_machines} machine${data.connected_machines === 1 ? '' : 's'} online` : 'Connected') : 'Reconnecting…'}
    </div>
  );
}

const iconButton = 'relative inline-flex h-8 w-8 items-center justify-center rounded-md text-muted transition-colors duration-fast hover:bg-card hover:text-fg';

function Notifications() {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const navigate = useNavigate();
  const { data, setData } = useApi(endpoints.notifications);
  const close = useCallback(() => setOpen(false), []);
  useClickOutside(ref, close, open);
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
      <button onClick={toggle} className={cn(iconButton, open && 'bg-card text-fg')} aria-label="Notifications" aria-expanded={open}>
        <Bell className="h-4 w-4" />
        {unread > 0 && <span className="absolute right-1.5 top-1.5 h-1.5 w-1.5 rounded-full bg-fg ring-2 ring-bg" />}
      </button>
      {open && (
        <div className="animate-pop absolute right-0 z-40 mt-2 w-80 max-w-[calc(100vw-2rem)] overflow-hidden rounded-lg border border-line bg-panel shadow-pop">
          <div className="flex items-center justify-between border-b border-line px-4 py-2.5">
            <span className="text-sm font-semibold">Notifications</span>
            {data && data.length > 0 && <span className="text-2xs text-subtle">{data.length} total</span>}
          </div>
          <div className="max-h-96 overflow-y-auto">
            {!data || data.length === 0 ? (
              <p className="px-4 py-10 text-center text-sm text-muted">You’re all caught up.</p>
            ) : (
              data.map((n) => (
                <button key={n.id} onClick={() => go(n)} className="block w-full border-b border-line/70 px-4 py-3 text-left transition-colors duration-fast last:border-0 hover:bg-card">
                  <div className="flex items-center justify-between gap-2">
                    <p className="text-sm font-medium text-fg">{n.title}</p>
                    <span className="shrink-0 text-2xs text-subtle">{ago(n.created_at)}</span>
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
  const close = useCallback(() => setOpen(false), []);
  useClickOutside(ref, close, open);
  if (!profile) return null;
  const initials = profile.full_name
    .split(' ')
    .map((p) => p[0])
    .slice(0, 2)
    .join('')
    .toUpperCase();
  const item = 'flex w-full items-center gap-2.5 px-3 py-2 text-sm text-muted transition-colors duration-fast hover:bg-card hover:text-fg';
  return (
    <div className="relative" ref={ref}>
      <button
        onClick={() => setOpen(!open)}
        className="flex h-8 w-8 items-center justify-center rounded-full border border-line bg-card text-2xs font-semibold tracking-wide transition-colors duration-fast hover:border-line-strong"
        aria-label="Profile menu"
        aria-expanded={open}
      >
        {initials}
      </button>
      {open && (
        <div className="animate-pop absolute right-0 z-40 mt-2 w-60 overflow-hidden rounded-lg border border-line bg-panel shadow-pop">
          <div className="border-b border-line px-3 py-3">
            <p className="truncate text-sm font-medium">{profile.full_name}</p>
            <p className="truncate text-xs text-muted">{profile.email}</p>
          </div>
          <div className="py-1">
            <Link to="/settings" onClick={() => setOpen(false)} className={item}>
              <UserIcon className="h-4 w-4" /> Profile & settings
            </Link>
            <a href={SITE.repoUrl} target="_blank" rel="noreferrer" className={item}>
              <BookOpen className="h-4 w-4" /> Documentation
            </a>
          </div>
          <div className="border-t border-line py-1">
            <button
              onClick={() => {
                signOut();
                navigate('/');
              }}
              className={item}
            >
              <LogOut className="h-4 w-4" /> Log out
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

function useCommands(): Command[] {
  const workloads = useApi(endpoints.workloads);
  return useMemo(() => {
    const pages: Command[] = NAV_GROUPS.flatMap((g) =>
      g.items.map((i) => ({ id: `page:${i.to}`, label: i.label, group: 'Pages', to: i.to, icon: i.icon, keywords: g.title })),
    );
    const actions: Command[] = [
      { id: 'act:new-job', label: 'Start a new job', group: 'Actions', to: '/jobs/new', icon: Plus, keywords: 'create run submit' },
      { id: 'act:add-machine', label: 'Add a machine', group: 'Actions', to: '/machines?add=1', icon: Cpu, keywords: 'share connect worker' },
      { id: 'act:browse', label: 'Browse machines for rent', group: 'Actions', to: '/marketplace?view=machines', icon: Clock, keywords: 'rent hourly' },
    ];
    const services: Command[] = (workloads.data ?? []).map((w) => ({
      id: `svc:${w.workload_type}`,
      label: w.title || WORKLOAD_LABEL[w.workload_type] || w.workload_type,
      group: 'Run a service',
      to: `/jobs/new/${w.workload_type}`,
      keywords: `${w.category} ${w.tagline}`,
    }));
    return [...actions, ...pages, ...services];
  }, [workloads.data]);
}

export function AppLayout() {
  const location = useLocation();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const commands = useCommands();
  const crumbs = crumbsFor(location.pathname);

  useEffect(() => setMobileOpen(false), [location.pathname]);

  const pageTitle = crumbs[crumbs.length - 1] === 'Details' ? crumbs[crumbs.length - 2] : crumbs[crumbs.length - 1];
  useEffect(() => {
    document.title = `${pageTitle} · ${SITE.name}`;
  }, [pageTitle]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setPaletteOpen((o) => !o);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  const isMac = typeof navigator !== 'undefined' && /Mac/i.test(navigator.platform);

  return (
    <div className="flex min-h-screen bg-bg">
      <aside className="sticky top-0 hidden h-screen w-60 shrink-0 border-r border-line bg-bg lg:block">
        <Sidebar />
      </aside>
      {mobileOpen && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div className="animate-fade absolute inset-0 bg-black/70" onClick={() => setMobileOpen(false)} />
          <aside className="animate-drawer absolute left-0 top-0 h-full w-64 border-r border-line bg-bg">
            <button className={cn(iconButton, 'absolute right-2 top-3')} onClick={() => setMobileOpen(false)} aria-label="Close menu">
              <X className="h-4 w-4" />
            </button>
            <Sidebar onNavigate={() => setMobileOpen(false)} />
          </aside>
        </div>
      )}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-14 items-center gap-3 border-b border-line bg-bg/80 px-4 backdrop-blur-md sm:px-6">
          <button className={cn(iconButton, 'lg:hidden')} onClick={() => setMobileOpen(true)} aria-label="Open menu">
            <Menu className="h-[18px] w-[18px]" />
          </button>
          <nav aria-label="Breadcrumb" className="flex min-w-0 items-center gap-1.5 text-sm">
            {crumbs.map((c, i) => (
              <span key={`${c}-${i}`} className="flex min-w-0 items-center gap-1.5">
                {i > 0 && <ChevronRight className="h-3.5 w-3.5 shrink-0 text-subtle" />}
                <span className={cn('truncate', i === crumbs.length - 1 ? 'font-medium text-fg' : 'hidden text-muted sm:inline')}>{c}</span>
              </span>
            ))}
          </nav>
          <div className="ml-auto flex items-center gap-1.5">
            <button
              onClick={() => setPaletteOpen(true)}
              className="hidden h-8 w-56 items-center gap-2 rounded-md border border-line bg-panel px-2.5 text-xs text-subtle transition-colors duration-fast hover:border-line-strong hover:text-muted sm:flex"
              aria-label="Open command menu"
            >
              <Search className="h-3.5 w-3.5" />
              <span className="flex-1 text-left">Search or jump to…</span>
              <span className="kbd">{isMac ? '⌘' : 'Ctrl'} K</span>
            </button>
            <button onClick={() => setPaletteOpen(true)} className={cn(iconButton, 'sm:hidden')} aria-label="Search">
              <Search className="h-4 w-4" />
            </button>
            <NetworkStatus />
            <Notifications />
            <ProfileMenu />
          </div>
        </header>
        <main className="flex-1 px-4 py-8 sm:px-6 lg:px-10">
          <div key={location.pathname} className="animate-enter mx-auto max-w-6xl">
            <Outlet />
          </div>
        </main>
        <footer className="border-t border-line px-4 py-4 sm:px-6 lg:px-10">
          <div className="mx-auto flex max-w-6xl flex-col gap-2 text-2xs text-subtle sm:flex-row sm:items-center sm:justify-between">
            <span>
              © {SITE.year} {SITE.name} · Designed and engineered by{' '}
              <a href={SITE.authorUrl} target="_blank" rel="noreferrer" className="text-muted transition-colors duration-fast hover:text-fg">
                {SITE.author}
              </a>
            </span>
            <span className="flex items-center gap-4">
              <a href={SITE.repoUrl} target="_blank" rel="noreferrer" className="transition-colors duration-fast hover:text-fg">Source</a>
              <a href={SITE.issuesUrl} target="_blank" rel="noreferrer" className="transition-colors duration-fast hover:text-fg">Report an issue</a>
              <span className="font-mono">v{SITE.version}</span>
            </span>
          </div>
        </footer>
      </div>
      <CommandPalette open={paletteOpen} onClose={() => setPaletteOpen(false)} commands={commands} />
    </div>
  );
}
