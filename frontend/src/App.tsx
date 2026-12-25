import { useEffect } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Navigate, Route, BrowserRouter, Routes, useLocation } from 'react-router-dom';
import { NavBar } from './components/NavBar';
import { TopRightDrawers } from './components/TopRightDrawers';
import { Dashboard } from './pages/Dashboard';
import { Transactions } from './pages/Transactions';
import { Import } from './pages/Import';
import { Compare } from './pages/Compare';
import { Recurring } from './pages/Recurring';
import { Training } from './pages/Training';
import { Conflicts } from './pages/Conflicts';
import { Trash } from './pages/Trash';
import { Settings } from './pages/Settings';
import { Admin } from './pages/Admin';
import { Login } from './pages/Login';
import { AccountView } from './pages/AccountView';
import { AccountSettings } from './pages/AccountSettings';
import { UndoProvider } from './lib/undo';
import { Phone } from './pages/Phone';
import { Queue } from './pages/Queue';
import { PhoneRequestDialog } from './components/PhoneRequestDialog';
import { api } from './lib/api';
import { showCurrency } from './lib/format';
import { hasPassedLoginGate } from './lib/loginGate';
import { useCapabilities } from './lib/useCapabilities';
import { ModeToggle } from './components/ModeToggle';
import { useNumbersShown } from './lib/numbers';

// Admin has no nav link to any of these, but the routes still exist - guard
// them directly so typing/pasting a URL (or a stale tab) can't land the
// admin profile on Settings et al., and can't land any other profile on
// /admin either.
function RequireNonAdmin({ children }: { children: React.ReactNode }) {
  const users = useQuery({ queryKey: ['users'], queryFn: () => api.listUsers() });
  const isAdmin = users.data?.some((u) => u.is_active && u.is_admin) ?? false;
  if (isAdmin) return <Navigate to="/admin" replace />;
  return <>{children}</>;
}

function RequireAdmin({ children }: { children: React.ReactNode }) {
  const users = useQuery({ queryKey: ['users'], queryFn: () => api.listUsers() });
  const isAdmin = users.data?.some((u) => u.is_active && u.is_admin) ?? false;
  if (users.data && !isAdmin) return <Navigate to="/" replace />;
  return <>{children}</>;
}

// Every fresh browser session (new tab, restart, plain reload with nothing
// in sessionStorage yet) lands on /login first, regardless of whatever
// tenant was last active server-side - picking a profile there is what
// marks this tab as past the gate (see lib/loginGate.ts for why
// sessionStorage, not a one-off in-memory flag, is the right lifetime for
// this). On the phone each browser has its own login, so "nobody is active"
// (logged out, or the cookie expired) is possible too, and means /login.
function RequireLoginGate({ children }: { children: React.ReactNode }) {
  const users = useQuery({ queryKey: ['users'], queryFn: () => api.listUsers() });
  const nobodyActive = users.data !== undefined && !users.data.some((u) => u.is_active);
  if (!hasPassedLoginGate() || nobodyActive) return <Navigate to="/login" replace />;
  return <>{children}</>;
}

function AppShell() {
  const location = useLocation();
  // One frontend build, served as-is by both the desktop app and the
  // phone's read-only host (android/app/src/main/python/server.py). Which
  // pages exist comes from backend/app/core/features.yaml, not from a second build.
  const { has } = useCapabilities();
  // Same query NavBar/UserSwitcher already run, so this is a cache hit -
  // just used here to decide whether Ask/Logs show at all.
  const users = useQuery({ queryKey: ['users'], queryFn: () => api.listUsers() });
  const isAdmin = users.data?.some((u) => u.is_active && u.is_admin) ?? false;

  const currency = useQuery({ queryKey: ['currency'], queryFn: api.getCurrency, retry: false });
  // Settings > Most used pages. A page counts once each time it's opened.
  const countPages = has('usage');
  useEffect(() => {
    if (countPages && location.pathname !== '/login') api.pageVisited(location.pathname).catch(() => {});
  }, [countPages, location.pathname]);
  // Amounts are written as they render (lib/format.ts): showing or hiding
  // them redraws the page, as a new currency does.
  const numbersShown = useNumbersShown();
  if (currency.data) showCurrency(currency.data);

  // /login is a standalone, full-screen page - just the theme toggle, no
  // sidebar, no "which profile is active" chrome at all, since the
  // whole point is picking one.
  if (location.pathname === '/login') {
    return (
      <>
        <div className="fixed right-4 top-2.5 z-40 md:right-6 md:top-4"><ModeToggle /></div>
        <Routes>
          <Route path="/login" element={<Login />} />
        </Routes>
      </>
    );
  }

  return (
    <div className="min-h-screen bg-background md:flex">
      <NavBar />
      {/* Rendered once, outside <Routes> - Ask's in-flight question and chat
          state must survive navigating between the left-nav tabs below, not
          just clicking around within one page. Both are meaningless for admin
          (no financial data of its own to ask about or sync), which gets just
          the theme toggle. position: fixed keeps this pinned to the viewport
          regardless of page scroll. */}
      {isAdmin ? (
        <div className="fixed right-4 top-2.5 z-40 md:right-6 md:top-4"><ModeToggle /></div>
      ) : (
        <TopRightDrawers />
      )}
      {!isAdmin && has('phone_inbox') && <PhoneRequestDialog />}
      {/* pt-16 (not py-8's 2rem) - the fixed top-right drawer bar above
          sits at top-4 and is taller than that gap, so any page's own
          top-right content (e.g. Transactions' "Edits locked" toggle)
          would otherwise visually collide with it. */}
      {/* Keyed, because charts and other memoised parts would keep the old
          symbol, or an amount after the eye hid it. Waits for the first answer,
          so no amount shows the wrong symbol. */}
      <main key={`${currency.data?.code}:${numbersShown}`} className="min-w-0 flex-1 px-4 pb-8 pt-20 md:px-6 md:pt-16">
        <div className="mx-auto max-w-6xl">
          {!currency.isPending && <Routes>
            <Route path="/" element={<RequireLoginGate><RequireNonAdmin><Dashboard /></RequireNonAdmin></RequireLoginGate>} />
            <Route path="/transactions" element={<RequireLoginGate><RequireNonAdmin><Transactions /></RequireNonAdmin></RequireLoginGate>} />
            {has('account_view') && <Route path="/account" element={<RequireLoginGate><RequireNonAdmin><AccountView /></RequireNonAdmin></RequireLoginGate>} />}
            {has('phone_inbox') && <Route path="/phone" element={<RequireLoginGate><RequireNonAdmin><Phone /></RequireNonAdmin></RequireLoginGate>} />}
            {has('phone_queue') && <Route path="/queue" element={<RequireLoginGate><RequireNonAdmin><Queue /></RequireNonAdmin></RequireLoginGate>} />}
            {has('recurring') && <Route path="/recurring" element={<RequireLoginGate><RequireNonAdmin><Recurring /></RequireNonAdmin></RequireLoginGate>} />}
            {has('ai') && <Route path="/training" element={<RequireLoginGate><Training /></RequireLoginGate>} />}
            {has('compare') && <Route path="/compare" element={<RequireLoginGate><RequireNonAdmin><Compare /></RequireNonAdmin></RequireLoginGate>} />}
            {has('trash') && <Route path="/trash" element={<RequireLoginGate><RequireNonAdmin><Trash /></RequireNonAdmin></RequireLoginGate>} />}
            {has('account_settings') && <Route path="/account-settings" element={<RequireLoginGate><RequireNonAdmin><AccountSettings /></RequireNonAdmin></RequireLoginGate>} />}
            {has('settings') && <Route path="/settings" element={<RequireLoginGate><RequireNonAdmin><Settings /></RequireNonAdmin></RequireLoginGate>} />}
            <Route path="/admin" element={<RequireLoginGate><RequireAdmin><Admin /></RequireAdmin></RequireLoginGate>} />
            {has('import') && <Route path="/import" element={<RequireLoginGate><RequireNonAdmin><Import /></RequireNonAdmin></RequireLoginGate>} />}
            {has('conflicts') && <Route path="/conflicts" element={<RequireLoginGate><RequireNonAdmin><Conflicts /></RequireNonAdmin></RequireLoginGate>} />}
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>}
        </div>
      </main>
    </div>
  );
}

export function App() {
  return (
    <BrowserRouter>
      <UndoProvider>
        <AppShell />
      </UndoProvider>
    </BrowserRouter>
  );
}
