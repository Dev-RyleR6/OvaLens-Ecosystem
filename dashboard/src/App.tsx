import { usePreferences } from './hooks/usePreferences';
import React from 'react';
import { Routes, Route, Navigate, useLocation } from 'react-router-dom';
import { AuthProvider, useAuth } from './context/AuthContext';
import { Navbar } from './components/Navbar';
import { Sidebar } from './components/Sidebar';
import { LoginPage } from './pages/LoginPage';
const OverviewPage = React.lazy(() => import('./pages/OverviewPage').then(module => ({ default: module.OverviewPage })));
const BatchesPage = React.lazy(() => import('./pages/BatchesPage').then(module => ({ default: module.BatchesPage })));
const ScanExplorerPage = React.lazy(() => import('./pages/ScanExplorerPage').then(module => ({ default: module.ScanExplorerPage })));
const AnalyticsPage = React.lazy(() => import('./pages/AnalyticsPage').then(module => ({ default: module.AnalyticsPage })));
const DevicesPage = React.lazy(() => import('./pages/DevicesPage').then(module => ({ default: module.DevicesPage })));
const NotificationsPage = React.lazy(() => import('./pages/NotificationsPage').then(module => ({ default: module.NotificationsPage })));
const UsersPage = React.lazy(() => import('./pages/UsersPage').then(module => ({ default: module.UsersPage })));
const SettingsPage = React.lazy(() => import('./pages/SettingsPage').then(module => ({ default: module.SettingsPage })));
const AuditLogsPage = React.lazy(() => import('./pages/AuditLogsPage').then(module => ({ default: module.AuditLogsPage })));
import { RoleProtectedRoute } from './components/RoleProtectedRoute';
import { ForcePasswordChangeScreen } from './components/ForcePasswordChangeScreen';
import './pages/LoginPage.css';

const ProtectedLayout: React.FC = () => {
  const { user, isAuthenticated, isLoading } = useAuth();
  const location = useLocation();
  const [isMobileSidebarOpen, setIsMobileSidebarOpen] = React.useState(false);
  const mainRef = React.useRef<HTMLElement>(null);
  React.useEffect(() => {
    mainRef.current?.scrollTo({ top: 0, behavior: 'instant' });
  }, [location.pathname]);

  if (isLoading) {
    return (
      <div className="login-page">
        <div className="auth-single-card text-center space-y-3 py-10">
          <div className="w-9 h-9 border-4 border-[#800000] border-t-transparent rounded-full animate-spin mx-auto" />
          <p className="text-sm font-semibold text-foreground">Initializing OvaLens Hatchery…</p>
          <p className="text-xs text-slate-500">Verifying your hatchery session</p>
        </div>
      </div>
    );
  }

  if (!isAuthenticated) {
    return <Navigate to="/login" replace />;
  }

  if (user?.must_change_password) {
    return <ForcePasswordChangeScreen />;
  }

  return (
    <div className="h-[100dvh] w-full overflow-hidden bg-background text-foreground flex flex-col font-sans relative">
      <a href="#main-content" className="skip-link">Skip to main content</a>
      <Navbar sidebarOpen={isMobileSidebarOpen} onToggleSidebar={() => setIsMobileSidebarOpen(prev => !prev)} />
      <div className="flex flex-1 min-h-0 overflow-hidden relative">
        <Sidebar isOpen={isMobileSidebarOpen} onClose={() => setIsMobileSidebarOpen(false)} />
        <main ref={mainRef} id="main-content" tabIndex={-1} className="dashboard-content min-w-0 flex-1 overflow-y-auto p-4 sm:p-6 md:p-8 w-full custom-scrollbar">
          <div key={location.pathname} className="batch-page-shell mx-auto min-w-0">
            <React.Suspense fallback={<p role="status" className="py-8 text-slate-600">Loading page…</p>}>
            <Routes location={location}>
              <Route path="/" element={<OverviewPage />} />
              <Route path="/batches" element={<BatchesPage />} />
              <Route path="/scans" element={<ScanExplorerPage />} />
              <Route path="/analytics" element={<AnalyticsPage />} />
              <Route path="/devices" element={<DevicesPage />} />
              <Route path="/notifications" element={<NotificationsPage />} />
              
              {/* RBAC Protected Administration Routes */}
              <Route
                path="/logs"
                element={
                  <RoleProtectedRoute allowedRoles={['ADMIN', 'MANAGER']} moduleName="Activity & Audit Logs">
                    <AuditLogsPage />
                  </RoleProtectedRoute>
                }
              />
              <Route
                path="/users"
                element={
                  <RoleProtectedRoute allowedRoles={['ADMIN']} moduleName="User & Access Control">
                    <UsersPage />
                  </RoleProtectedRoute>
                }
              />
              <Route
                path="/settings"
                element={
                  <RoleProtectedRoute allowedRoles={['ADMIN', 'MANAGER', 'OPERATOR']} moduleName="Settings">
                    <SettingsPage />
                  </RoleProtectedRoute>
                }
              />
              <Route path="*" element={<div className="space-y-4"><h1>Page not found</h1><a href="/" className="primary-action">Return to overview</a></div>} />
            </Routes>
            </React.Suspense>
          </div>
        </main>
      </div>
    </div>
  );
};

export const App: React.FC = () => {
  const { theme, tableDensity } = usePreferences();
  React.useEffect(() => {
    document.documentElement.dataset.theme = theme;
    document.documentElement.dataset.density = tableDensity;
    document.documentElement.style.colorScheme = theme;
  }, [theme, tableDensity]);
  return (
    <AuthProvider>
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route path="/*" element={<ProtectedLayout />} />
      </Routes>
    </AuthProvider>
  );
};

export default App;
