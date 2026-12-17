import { useQuery } from '@tanstack/react-query';
import { NavLink } from 'react-router-dom';
import {
  AlertTriangle, ArrowLeftRight, BookOpen, GitCompare, LayoutDashboard,
  ShieldCheck, Settings, Trash2, Upload,
} from 'lucide-react';
import { api } from '@/lib/api';
import { cn } from '@/lib/utils';
import { useCapabilities } from '@/lib/useCapabilities';
import { SyncStatusWidget } from './SyncStatus';
import { UserSwitcher } from './UserSwitcher';

const LINKS = [
  { to: '/', label: 'Dashboard', end: true, icon: LayoutDashboard },
  { to: '/transactions', label: 'Transactions', icon: ArrowLeftRight },
  { to: '/import', label: 'Import', icon: Upload },
  { to: '/compare', label: 'Compare', icon: GitCompare },
  { to: '/conflicts', label: 'Conflicts', icon: AlertTriangle },
  { to: '/trash', label: 'Trash', icon: Trash2 },
  { to: '/settings', label: 'Settings', icon: Settings },
];

const ADMIN_LINKS = [
  { to: '/admin', label: 'Admin', end: true, icon: ShieldCheck },
];

// Ask and Logs live in TopRightDrawers (rendered from App.tsx) instead of
// here - they're drawers reachable from every page, not routed tabs.
export function NavBar() {
  const { readOnly, loaded } = useCapabilities();
  // Same query UserSwitcher already runs, so this is a cache hit, not an
  // extra request - just used here to decide the nav's whole shape. Only
  // enabled once we know we're NOT talking to the Android read-only server,
  // which has no /api/users at all.
  const users = useQuery({
    queryKey: ['users'], queryFn: () => api.listUsers(), enabled: loaded && !readOnly,
  });
  const isAdmin = !readOnly && (users.data?.some((u) => u.is_active && u.is_admin) ?? false);
  // admin isn't a financial profile - it never has transactions of its own,
  // so it gets only user management, not the rest of the app's nav. The
  // Android server only exposes Dashboard + Transactions (both list-only,
  // see useCapabilities()'s readOnly branch in each page) - Import/Compare/
  // Conflicts/Trash/Settings all assume write endpoints it doesn't have.
  const links = readOnly ? LINKS.slice(0, 2) : isAdmin ? ADMIN_LINKS : LINKS;

  return (
    <aside className="sticky top-0 flex h-screen w-60 shrink-0 flex-col border-r bg-card/80 backdrop-blur supports-backdrop-filter:bg-card/60">
      <div className="flex items-center gap-2 px-5 py-4 text-[15px] font-semibold">
        <img src="/favicon.svg" alt="" className="size-6 shrink-0 rounded-md" />
        Budget Tracker
      </div>
      <nav className="flex flex-1 flex-col gap-0.5 overflow-y-auto px-3">
        {links.map((l) => (
          <NavLink
            key={l.to}
            to={l.to}
            end={l.end}
            className={({ isActive }) =>
              cn(
                'flex items-center gap-2.5 rounded-md px-3 py-2 text-sm font-medium transition-colors',
                isActive
                  ? 'bg-accent text-accent-foreground'
                  : 'text-muted-foreground hover:bg-accent/60 hover:text-foreground',
              )
            }
          >
            <l.icon className="size-4 shrink-0" />
            {l.label}
          </NavLink>
        ))}
        {/* Static pages from frontend/public/docs, not React routes - a plain
            full-page link (not a NavLink) so the SPA router doesn't swallow the URL;
            it opens in the same tab, and the docs' "← App" link comes back. Admin
            only: the server refuses /docs and its live endpoints otherwise. */}
        {isAdmin && (
          <a
            href="/docs/index.html"
            className="mt-auto mb-1 flex items-center gap-2.5 rounded-md px-3 py-2 text-sm font-medium text-muted-foreground transition-colors hover:bg-accent/60 hover:text-foreground"
          >
            <BookOpen className="size-4 shrink-0" />
            Docs
          </a>
        )}
      </nav>
      <div className="flex flex-col gap-2.5 border-t px-3 py-3">
        <UserSwitcher />
        {!isAdmin && !readOnly && <SyncStatusWidget />}
      </div>
    </aside>
  );
}
