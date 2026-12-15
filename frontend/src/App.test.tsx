import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import App from './App';
import { ContributionJourney, MachineBadges } from './components/domain';
import { endpoints, type CreditSummary } from './lib/api';
import { useSession } from './lib/store';
import { validateRegistration } from './pages/AuthPage';

const summary = (over: Partial<CreditSummary> = {}): CreditSummary => ({
  available: 650,
  reserved: 0,
  lifetime_earned: 650,
  lifetime_spent: 0,
  unlock_threshold: 1000,
  remaining_to_unlock: 350,
  progress_percent: 65,
  borrow_unlocked: false,
  borrow_unlocked_at: null,
  platform_reward_per_task: 50,
  borrow_credits_per_task: 10,
  contribution_earned_today: 0,
  contribution_daily_cap: 1000,
  ...over,
});

describe('LendR web', () => {
  beforeEach(() => {
    localStorage.clear();
    vi.restoreAllMocks();
    useSession.setState({ token: null, profile: null, restoring: false });
    vi.spyOn(endpoints, 'health').mockResolvedValue({ status: 'ok', dependencies: { postgres: { status: 'ok' }, redis: { status: 'ok' } } });
  });

  it('shows the concept and registration form when signed out', () => {
    render(<App />);
    expect(screen.getByText(/spend credits/)).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Sign up' })).toBeInTheDocument();
    expect(screen.getByLabelText('Confirm password')).toBeInTheDocument();
  });

  it('validates registration before calling the API', async () => {
    const register = vi.spyOn(endpoints, 'register');
    render(<App />);
    fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'Ada Lovelace' } });
    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'ada@example.com' } });
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'Password123' } });
    fireEvent.change(screen.getByLabelText('Confirm password'), { target: { value: 'Password124' } });
    fireEvent.submit(screen.getByLabelText('Name').closest('form')!);
    expect(await screen.findByText('Passwords do not match.')).toBeInTheDocument();
    expect(register).not.toHaveBeenCalled();
  });

  it('registration validator rules', () => {
    expect(validateRegistration({ full_name: 'A', email: 'x', password: 'short', confirm: 'nope' })).toEqual({
      full_name: 'Enter your full name.',
      email: 'Enter a valid email address.',
      password: 'Use at least 8 characters.',
      confirm: 'Passwords do not match.',
    });
    expect(validateRegistration({ full_name: 'Ada L', email: 'a@b.co', password: 'Password1', confirm: 'Password1' })).toEqual({});
  });

  it('shows contribution progress until 1,000 credits, then the unlocked state', () => {
    const { rerender } = render(<MemoryRouter><ContributionJourney summary={summary()} /></MemoryRouter>);
    expect(screen.getByText('Progress to borrowing')).toBeInTheDocument();
    expect(screen.getByText('65%')).toBeInTheDocument();
    expect(screen.getByText('350 to go')).toBeInTheDocument();
    rerender(<MemoryRouter><ContributionJourney summary={summary({ borrow_unlocked: true, lifetime_earned: 1200, available: 100 })} /></MemoryRouter>);
    expect(screen.getByText('You can borrow now.')).toBeInTheDocument();
  });

  it('labels machine states from real connection data', () => {
    const { rerender } = render(<MachineBadges machine={{ connected: false, status: 'offline', is_sharing: false, ever_connected: false }} />);
    expect(screen.getByText('Waiting for worker')).toBeInTheDocument();
    rerender(<MachineBadges machine={{ connected: true, status: 'busy', is_sharing: true, ever_connected: true }} />);
    expect(screen.getByText('Online')).toBeInTheDocument();
    expect(screen.getByText('Busy')).toBeInTheDocument();
    expect(screen.getByText('Sharing')).toBeInTheDocument();
    rerender(<MachineBadges machine={{ connected: false, status: 'offline', is_sharing: true, ever_connected: true }} />);
    expect(screen.getByText('Offline')).toBeInTheDocument();
  });

  it('renders the signed-in overview from API data', async () => {
    localStorage.setItem('lendr_token', 't');
    useSession.setState({
      token: 't',
      restoring: false,
      profile: {
        id: 'u1', full_name: 'Ada Lovelace', email: 'ada@example.com', created_at: '2026-12-01T00:00:00Z',
        borrow_unlocked: false, borrow_unlocked_at: null, available_credits: 650, reserved_credits: 0,
        lifetime_earned: 650, lifetime_spent: 0, unlock_threshold: 1000,
      },
    });
    vi.spyOn(endpoints, 'me').mockResolvedValue(useSession.getState().profile!);
    vi.spyOn(endpoints, 'credits').mockResolvedValue(summary());
    vi.spyOn(endpoints, 'machines').mockResolvedValue([]);
    vi.spyOn(endpoints, 'daily').mockResolvedValue([]);
    vi.spyOn(endpoints, 'notifications').mockResolvedValue([]);
    vi.spyOn(endpoints, 'network').mockResolvedValue({
      connected_machines: 0, sharing_machines: 0, available_machines: 0, available_cores: 0, available_ram: 0,
      active_tasks: 0, active_jobs: 0, completed_jobs_24h: 0, total_users: 1, recent_completed: [],
    });
    render(<App />);
    await waitFor(() => expect(screen.getByRole('heading', { name: 'Credits' })).toBeInTheDocument());
    expect(await screen.findByText('No machines yet.')).toBeInTheDocument();
    expect(screen.getByText('Recently finished')).toBeInTheDocument();
    expect(screen.getAllByText('Marketplace').length).toBeGreaterThan(0);
  });
});
