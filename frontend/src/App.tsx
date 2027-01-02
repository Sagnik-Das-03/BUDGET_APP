import { lazy, Suspense, useEffect } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Navigate, Route, BrowserRouter, Routes, useLocation } from 'react-router-dom';
import { NavBar } from './components/NavBar';
import { ClosingScreen } from './components/ClosingScreen';
import { RestartScreen } from './components/RestartScreen';
import { useClosing } from './lib/closing';
import { TopRightDrawers } from './components/TopRightDrawers';
import { AskChatProvider } from './lib/askChat';
import { Login } from './pages/Login';
import { UndoProvider } from './lib/undo';
import { PhoneRequestDialog } from './components/PhoneRequestDialog';
import { api } from './lib/api';
import { showCurrency } from './lib/format';
import { hasPassedLoginGate } from './lib/loginGate';
import { useCapabilities } from './lib/useCapabilities';
import { ModeToggle } from './components/ModeToggle';
import { useNumbersShown } from './lib/numbers';

// Each page is fetched when it is first opened, not all of them with the first
// screen: the charts alone are most of the app's size.
// After an update a tab opened before it asks for files that are gone: it
// loads the new version once instead of showing a blank page.
function page<T>(load: () => Promise<T>, pick: (m: T) => React.ComponentType) {
  return lazy(() => load().then((m) => {
    sessionStorage.removeItem('budget_tracker.reloaded');  // so the next update reloads too
    return { default: pick(m) };
  }).catch((e) => {
    if (sessionStorage.getItem('budget_tracker.reloaded')) throw e;
    sessionStorage.setItem('budget_tracker.reloaded', '1');
    location.reload();
    return new Promise<never>(() => {});
  }));
}
const Dashboard = page(() => import('./pages/Dashboard'), (m) => m.Dashboard);
const Transactions = page(() => import('./pages/Transactions'), (m) => m.Transactions);
const Import = page(() => import('./pages/Import'), (m) => m.Import);
const Compare = page(() => import('./pages/Compare'), (m) => m.Compare);
const Recurring = page(() => import('./pages/Recurring'), (m) => m.Recurring);
const Training = page(() => import('./pages/Training'), (m) => m.Training);
const Chat = page(() => import('./pages/Chat'), (m) => m.Chat);
const Conflicts = page(() => import('./pages/Conflicts'), (m) => m.Conflicts);
const Trash = page(() => import('./pages/Trash'), (m) => m.Trash);
const Settings = page(() => import('./pages/Settings'), (m) => m.Settings);
const Admin = page(() => import('./pages/Admin'), (m) => m.Admin);
const AccountView = page(() => import('./pages/AccountView'), (m) => m.AccountView);
const AccountSettings = page(() => import('./pages/AccountSettings'), (m) => m.AccountSettings);
const Phone = page(() => import('./pages/Phone'), (m) => m.Phone);
const Queue = page(() => import('./pages/Queue'), (m) => m.Queue);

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
  const { has, aiFor } = useCapabilities();
  // Same query NavBar/UserSwitcher already run, so this is a cache hit -
  // just used here to decide whether Ask/Logs show at all.
  const users = useQuery({ queryKey: ['users'], queryFn: () => api.listUsers() });
  const isAdmin = users.data?.some((u) => u.is_active && u.is_admin) ?? false;

  const currency = useQuery({ queryKey: ['currency'], queryFn: api.getCurrency, retry: false });
  // Settings > Most used pages. A page counts once each time it's opened.
  const countPages = has('usage');
  useEffect(() => {
    // The page, not the item in it: /chat/12 counts as /chat.
    if (countPages && location.pathname !== '/login') api.pageVisited(`/${location.pathname.split('/')[1]}`).catch(() => {});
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
    <AskChatProvider enabled={!isAdmin && aiFor('query_parse') === 'ready'}>
    <div className="min-h-screen bg-background md:flex">
      {/* For the keyboard: the first Tab offers to jump past the menu. */}
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-[70] focus:rounded-md focus:bg-background focus:px-3 focus:py-2 focus:text-sm focus:shadow-md focus:ring-2 focus:ring-ring">
        Skip to content
      </a>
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
      <main id="main" tabIndex={-1} key={`${currency.data?.code}:${numbersShown}`} className="min-w-0 outline-none flex-1 px-4 pb-8 pt-20 md:px-6 md:pt-16">
        <div className="mx-auto max-w-6xl">
          {!currency.isPending && <Suspense fallback={<p className="p-6 text-sm text-muted-foreground">Loading…</p>}><Routes>
            <Route path="/" element={<RequireLoginGate><RequireNonAdmin><Dashboard /></RequireNonAdmin></RequireLoginGate>} />
            <Route path="/transactions" element={<RequireLoginGate><RequireNonAdmin><Transactions /></RequireNonAdmin></RequireLoginGate>} />
            {has('account_view') && <Route path="/account" element={<RequireLoginGate><RequireNonAdmin><AccountView /></RequireNonAdmin></RequireLoginGate>} />}
            {has('phone_inbox') && <Route path="/phone" element={<RequireLoginGate><RequireNonAdmin><Phone /></RequireNonAdmin></RequireLoginGate>} />}
            {has('phone_queue') && <Route path="/queue" element={<RequireLoginGate><RequireNonAdmin><Queue /></RequireNonAdmin></RequireLoginGate>} />}
            {has('recurring') && <Route path="/recurring" element={<RequireLoginGate><RequireNonAdmin><Recurring /></RequireNonAdmin></RequireLoginGate>} />}
            {has('ai') && <Route path="/training" element={<RequireLoginGate><Training /></RequireLoginGate>} />}
            {has('ai') && <Route path="/chat" element={<RequireLoginGate><RequireNonAdmin><Chat /></RequireNonAdmin></RequireLoginGate>} />}
            {has('ai') && <Route path="/chat/:threadId" element={<RequireLoginGate><RequireNonAdmin><Chat /></RequireNonAdmin></RequireLoginGate>} />}
            {has('compare') && <Route path="/compare" element={<RequireLoginGate><RequireNonAdmin><Compare /></RequireNonAdmin></RequireLoginGate>} />}
            {has('trash') && <Route path="/trash" element={<RequireLoginGate><RequireNonAdmin><Trash /></RequireNonAdmin></RequireLoginGate>} />}
            {has('account_settings') && <Route path="/account-settings" element={<RequireLoginGate><RequireNonAdmin><AccountSettings /></RequireNonAdmin></RequireLoginGate>} />}
            {has('settings') && <Route path="/settings" element={<RequireLoginGate><RequireNonAdmin><Settings /></RequireNonAdmin></RequireLoginGate>} />}
            <Route path="/admin" element={<RequireLoginGate><RequireAdmin><Admin /></RequireAdmin></RequireLoginGate>} />
            {has('import') && <Route path="/import" element={<RequireLoginGate><RequireNonAdmin><Import /></RequireNonAdmin></RequireLoginGate>} />}
            {has('conflicts') && <Route path="/conflicts" element={<RequireLoginGate><RequireNonAdmin><Conflicts /></RequireNonAdmin></RequireLoginGate>} />}
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes></Suspense>}
        </div>
      </main>
    </div>
    </AskChatProvider>
  );
}

export function App() {
  // "Sync and close" or a restart: nothing of the app stays, so nothing asks the stopping server.
  const leaving = useClosing();
  if (leaving === 'close') return <ClosingScreen />;
  if (leaving === 'restart') return <RestartScreen />;
  return (
    <BrowserRouter basename={import.meta.env.BASE_URL.replace(/\/$/, '')}>
      <UndoProvider>
        <AppShell />
      </UndoProvider>
    </BrowserRouter>
  );
}
