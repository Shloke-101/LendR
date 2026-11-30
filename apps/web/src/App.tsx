import { useEffect } from 'react';
import { Sidebar } from '@/components/layout/Sidebar';
import { Topbar } from '@/components/layout/Topbar';
import { AuthPage } from '@/pages/AuthPage';
import { JobsPage } from '@/pages/JobsPage';
import { MarketplacePage } from '@/pages/MarketplacePage';
import { MyComputePage } from '@/pages/MyComputePage';
import { OverviewPage } from '@/pages/OverviewPage';
import { PointsPage } from '@/pages/PointsPage';
import { SettingsPage } from '@/pages/SettingsPage';
import { useAppStore } from '@/store/useAppStore';

export function App() {
  const { activeSection, token, user, refreshHealth, restoreSession, connectLiveUpdates } =
    useAppStore();

  useEffect(() => {
    void refreshHealth();
    void restoreSession();
  }, [refreshHealth, restoreSession]);

  useEffect(() => {
    if (!token || !user) return;
    return connectLiveUpdates();
  }, [token, user, connectLiveUpdates]);

  if (!token || !user) {
    return <AuthPage />;
  }

  return (
    <div className="flex min-h-screen bg-background text-slate-100">
      <Sidebar />
      <div className="flex min-w-0 flex-1 flex-col">
        <Topbar />
        <main className="flex-1 p-6 lg:p-8">
          <div className="mx-auto max-w-6xl">
            {activeSection === 'overview' && <OverviewPage />}
            {activeSection === 'compute' && <MyComputePage />}
            {activeSection === 'jobs' && <JobsPage />}
            {activeSection === 'marketplace' && <MarketplacePage />}
            {activeSection === 'points' && <PointsPage />}
            {activeSection === 'settings' && <SettingsPage />}
          </div>
        </main>
      </div>
    </div>
  );
}

export default App;
