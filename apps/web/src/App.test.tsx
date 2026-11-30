import { render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import App from './App';
import * as api from './lib/api';
import { useAppStore } from './store/useAppStore';

describe('LendR App', () => {
  beforeEach(() => {
    localStorage.clear();
    useAppStore.setState({
      token: null,
      user: null,
      activeSection: 'overview',
      dashboard: null,
      myNodes: [],
      networkNodes: [],
      jobs: [],
      workloads: [],
      pointsBalance: null,
      pointsHistory: [],
      settings: null,
    });
  });

  it('renders authentication view when signed out', () => {
    vi.spyOn(api, 'fetchHealth').mockResolvedValue({
      status: 'ok',
      service: 'lendr-api',
      environment: 'development',
      timestamp: '2026-11-28T00:00:00Z',
      dependencies: { postgres: { status: 'ok' }, redis: { status: 'ok' } },
    });

    render(<App />);
    expect(screen.getByText('Sign in to LendR')).toBeInTheDocument();
  });

  it('renders authenticated dashboard, points, and navigation sections', async () => {
    localStorage.setItem('lendr_token', 'test-jwt');
    vi.spyOn(api, 'fetchHealth').mockResolvedValue({
      status: 'ok',
      service: 'lendr-api',
      environment: 'development',
      timestamp: '2026-11-28T00:00:00Z',
      dependencies: { postgres: { status: 'ok' }, redis: { status: 'ok' } },
    });
    vi.spyOn(api, 'fetchMe').mockResolvedValue({
      id: 'user-1',
      email: 'alice@lendr.dev',
      created_at: '2026-11-28T00:00:00Z',
    });
    vi.spyOn(api, 'fetchDashboardSummary').mockResolvedValue({
      spendable_balance: 120,
      lifetime_earned: 120,
      lifetime_spent: 0,
      reserved_balance: 0,
      borrow_unlocked: false,
      borrow_unlock_threshold: 1000,
      connected_devices: 1,
      total_devices: 1,
      total_compute_tasks: 12,
      active_jobs: 0,
      completed_jobs: 3,
      demo_reward_rate_per_task: 10,
      activity_series: [],
      recent_activity: [],
    });
    vi.spyOn(api, 'fetchMyNodes').mockResolvedValue([]);
    vi.spyOn(api, 'fetchNetworkNodes').mockResolvedValue([]);
    vi.spyOn(api, 'fetchJobs').mockResolvedValue([]);
    vi.spyOn(api, 'fetchMarketplaceWorkloads').mockResolvedValue([]);
    vi.spyOn(api, 'fetchPointsBalance').mockResolvedValue({
      spendable_balance: 120,
      lifetime_earned: 120,
      lifetime_spent: 0,
      reserved_balance: 0,
      borrow_unlocked: false,
      borrow_unlock_threshold: 1000,
      progress_percent: 12,
    });
    vi.spyOn(api, 'fetchPointsHistory').mockResolvedValue([]);
    vi.spyOn(api, 'fetchSettings').mockResolvedValue({
      max_cpu_percent: 80,
      max_ram_percent: 70,
      idle_only_mode: false,
      start_automatically: false,
      battery_restrictions: true,
      temperature_restrictions: true,
    });

    render(<App />);

    expect(await screen.findByText('Network Online')).toBeInTheDocument();
    expect((await screen.findAllByText('120 LP')).length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText('alice@lendr.dev')).toBeInTheDocument();
    expect(screen.getByText('My Compute')).toBeInTheDocument();
    expect(screen.getByText('Marketplace')).toBeInTheDocument();
  });
});
