import { useQuery } from '@tanstack/react-query';
import { Navigate, Route, BrowserRouter, Routes, useLocation } from 'react-router-dom';
import { NavBar } from './components/NavBar';
import { TopRightDrawers } from './components/TopRightDrawers';
import { Dashboard } from './pages/Dashboard';
import { Transactions } from './pages/Transactions';
import { Import } from './pages/Import';
import { Compare } from './pages/Compare';
import { Conflicts } from './pages/Conflicts';
import { Trash } from './pages/Trash';
import { Settings } from './pages/Settings';
import { Admin } from './pages/Admin';
import { Login } from './pages/Login';
import { api } from './lib/api';
import { hasPassedLoginGate } from './lib/loginGate';
import { useCapabilities } from './lib/useCapabilities';
import { ModeToggle } from './components/ModeToggle';

// Admin has no nav link to any of these, but the routes still exist - guard
// them directly so typing/pasting a URL (or a stale tab) can't land the
// admin profile on Settings et al., and can't land any other profile on
// /admin either.
function RequireNonAdmin({ children }: { children: React.ReactNode }) {
  const users = useQuery({ queryKey: ['users'], queryFn: () => api.listUsers() });
  const isAdmin = users.data?.some((u) => u.is_active && u.username.toLowerCase() === 'admin') ?? false;
  if (isAdmin) return <Navigate to="/admin" replace />;
  return <>{children}</>;
}

function RequireAdmin({ children }: { children: React.ReactNode }) {
  const users = useQuery({ queryKey: ['users'], queryFn: () => api.listUsers() });
  const isAdmin = users.data?.some((u) => u.is_active && u.username.toLowerCase() === 'admin') ?? false;
  if (users.data && !isAdmin) return <Navigate to="/" replace />;
  return <>{children}</>;
}

// Every fresh browser session (new tab, restart, plain reload with nothing
// in sessionStorage yet) lands on /login first, regardless of whatever
// tenant was last active server-side - picking a profile there is what
// marks this tab as past the gate (see lib/loginGate.ts for why
// sessionStorage, not a one-off in-memory flag, is the right lifetime for
// this). Desktop only - the Android read-only host has its own, much
// simpler viewer-switch flow and never reaches this component at all.
function RequireLoginGate({ children }: { children: React.ReactNode }) {
  if (!hasPassedLoginGate()) return <Navigate to="/login" replace />;
  return <>{children}</>;
}

function AppShell() {
  const location = useLocation();
  // Single frontend build, served as-is by both the desktop app and the
  // Android read-only server (android_dashboard/server.py) - which routes/
  // drawers/nav mount is decided here at runtime from that server's
  // /api/sync/config, instead of shipping a second trimmed build+entry.
  const { readOnly } = useCapabilities();
  // Same query NavBar/UserSwitcher already run, so this is a cache hit -
  // just used here to decide whether Ask/Logs show at all.
  const users = useQuery({ queryKey: ['users'], queryFn: () => api.listUsers(), enabled: !readOnly });
  const isAdmin = !readOnly && (users.data?.some((u) => u.is_active && u.username.toLowerCase() === 'admin') ?? false);

  // /login is a standalone, full-screen page - no sidebar, no fixed
  // top-right bar, no "which profile is active" chrome at all, since the
  // whole point is picking one. Android never lands here (see
  // RequireLoginGate above).
  if (!readOnly && location.pathname === '/login') {
    return (
      <Routes>
        <Route path="/login" element={<Login />} />
      </Routes>
    );
  }

  return (
    <div className="flex min-h-screen bg-background">
      <NavBar />
      {/* Rendered once, outside <Routes> - Ask's in-flight question and chat
          state must survive navigating between the left-nav tabs below, not
          just clicking around within one page. Ask/Logs need endpoints the
          read-only server doesn't implement (readOnly), and are meaningless
          for admin (no financial data of its own to ask about or sync) -
          both get just the theme toggle in their place. position: fixed
          keeps this pinned to the viewport regardless of page scroll. */}
      {readOnly || isAdmin ? (
        <div className="fixed right-6 top-4 z-40"><ModeToggle /></div>
      ) : (
        <TopRightDrawers />
      )}
      {/* pt-16 (not py-8's 2rem) - the fixed top-right drawer bar above
          sits at top-4 and is taller than that gap, so any page's own
          top-right content (e.g. Transactions' "Edits locked" toggle)
          would otherwise visually collide with it. */}
      <main className="min-w-0 flex-1 px-6 pb-8 pt-16">
        <div className="mx-auto max-w-6xl">
          {readOnly ? (
            <Routes>
              <Route path="/" element={<Dashboard />} />
              <Route path="/transactions" element={<Transactions />} />
              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          ) : (
            <Routes>
              <Route path="/" element={<RequireLoginGate><RequireNonAdmin><Dashboard /></RequireNonAdmin></RequireLoginGate>} />
              <Route path="/transactions" element={<RequireLoginGate><RequireNonAdmin><Transactions /></RequireNonAdmin></RequireLoginGate>} />
              <Route path="/import" element={<RequireLoginGate><RequireNonAdmin><Import /></RequireNonAdmin></RequireLoginGate>} />
              <Route path="/compare" element={<RequireLoginGate><RequireNonAdmin><Compare /></RequireNonAdmin></RequireLoginGate>} />
              <Route path="/conflicts" element={<RequireLoginGate><RequireNonAdmin><Conflicts /></RequireNonAdmin></RequireLoginGate>} />
              <Route path="/trash" element={<RequireLoginGate><RequireNonAdmin><Trash /></RequireNonAdmin></RequireLoginGate>} />
              <Route path="/settings" element={<RequireLoginGate><RequireNonAdmin><Settings /></RequireNonAdmin></RequireLoginGate>} />
              <Route path="/admin" element={<RequireLoginGate><RequireAdmin><Admin /></RequireAdmin></RequireLoginGate>} />
            </Routes>
          )}
        </div>
      </main>
    </div>
  );
}

export function App() {
  return (
    <BrowserRouter>
      <AppShell />
    </BrowserRouter>
  );
}
