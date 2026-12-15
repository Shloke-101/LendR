import { useEffect, useRef } from 'react';
import { BrowserRouter, Link, Route, Routes } from 'react-router-dom';
import { AppLayout } from '@/components/layout/AppLayout';
import { Button, Spinner, Toaster } from '@/components/ui';
import { AuthPage } from '@/pages/AuthPage';
import { CirclesPage } from '@/pages/CirclesPage';
import { CreditsPage } from '@/pages/CreditsPage';
import { JobDetailPage } from '@/pages/JobDetailPage';
import { JobsPage } from '@/pages/JobsPage';
import { MachineDetailPage } from '@/pages/MachineDetailPage';
import { MachinesPage } from '@/pages/MachinesPage';
import { MarketMachinePage } from '@/pages/MarketMachinePage';
import { MarketplacePage } from '@/pages/MarketplacePage';
import { NewJobPage } from '@/pages/NewJobPage';
import { OverviewPage } from '@/pages/OverviewPage';
import { RentalsPage } from '@/pages/RentalsPage';
import { SettingsPage } from '@/pages/SettingsPage';
import { toast, useSession } from '@/lib/store';

function NotFound() {
  return (
    <div className="py-20 text-center">
      <p className="text-sm text-muted">Page not found.</p>
      <Link to="/" className="mt-4 inline-block"><Button variant="secondary" size="sm">Back to overview</Button></Link>
    </div>
  );
}

/** Celebrate the moment lifetime earnings cross the unlock threshold. */
function useUnlockCelebration() {
  const unlocked = useSession((s) => s.profile?.borrow_unlocked);
  const previous = useRef<boolean | undefined>(undefined);
  useEffect(() => {
    if (previous.current === false && unlocked === true) {
      toast.success("Borrowing unlocked! You earned 1,000 credits. You can now borrow from other people's machines.");
    }
    if (unlocked !== undefined) previous.current = unlocked;
  }, [unlocked]);
}

export function App() {
  const { token, profile, restoring, restore, connectLive, checkHealth } = useSession();
  useUnlockCelebration();

  useEffect(() => {
    void restore();
    void checkHealth();
  }, [restore, checkHealth]);

  useEffect(() => {
    if (!token || !profile) return;
    return connectLive();
    // Reconnect only when the signed-in user changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token, profile?.id]);

  if (restoring) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-bg">
        <Spinner />
      </div>
    );
  }

  return (
    <BrowserRouter>
      {!token || !profile ? (
        <AuthPage />
      ) : (
        <Routes>
          <Route element={<AppLayout />}>
            <Route index element={<OverviewPage />} />
            <Route path="machines" element={<MachinesPage />} />
            <Route path="machines/:id" element={<MachineDetailPage />} />
            <Route path="marketplace" element={<MarketplacePage />} />
            <Route path="marketplace/:id" element={<MarketMachinePage />} />
            <Route path="jobs" element={<JobsPage />} />
            <Route path="jobs/new" element={<NewJobPage />} />
            <Route path="jobs/new/:workload" element={<NewJobPage />} />
            <Route path="jobs/:id" element={<JobDetailPage />} />
            <Route path="rentals" element={<RentalsPage />} />
            <Route path="circles" element={<CirclesPage />} />
            <Route path="credits" element={<CreditsPage />} />
            <Route path="settings" element={<SettingsPage />} />
            <Route path="*" element={<NotFound />} />
          </Route>
        </Routes>
      )}
      <Toaster />
    </BrowserRouter>
  );
}

export default App;
