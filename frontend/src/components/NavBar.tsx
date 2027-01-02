import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { NavLink, useLocation } from 'react-router-dom';
import { BookOpen, Menu, Power } from 'lucide-react';
import { startClosing } from '@/lib/closing';
import { useConfirmDialog } from '@/lib/useConfirmDialog';
import { ModeToggle } from './ModeToggle';
import { ADMIN_LINKS, LINKS, type NavItem } from '@/lib/navLinks';
import { api } from '@/lib/api';
import { cn } from '@/lib/utils';
import { useCapabilities } from '@/lib/useCapabilities';
import { usePhoneInbox } from '@/lib/usePhoneInbox';
import { SyncStatusWidget } from './SyncStatus';
import { UpdateNotice } from './UpdateNotice';
import { BackupNudge } from './BackupCard';
import { UserSwitcher } from './UserSwitcher';
import { useProfileColors } from '../lib/useProfileColors';
import { Version } from '@/components/Version'
import { Button } from '@/components/ui/button';
import { Sheet, SheetContent, SheetDescription, SheetTitle, SheetTrigger } from '@/components/ui/sheet';


// Ask and Logs live in TopRightDrawers (rendered from App.tsx) instead of
// here - they're drawers reachable from every page, not routed tabs.
function NavContent({ onNavigate }: { onNavigate?: () => void }) {
  const { readOnly, has, canClose } = useCapabilities();
  const { confirm, dialog: closeDialog } = useConfirmDialog();
  // Stops the app on this computer, after sending what Google Sheets hasn't got yet (components/ClosingScreen.tsx).
  const closeApp = (
    <Button variant="ghost" size="sm" className="h-7 shrink-0 gap-1.5 px-2 text-xs text-muted-foreground hover:text-foreground"
      title="Close Budget Tracker on this computer"
      onClick={async () => {
        if (await confirm('What your Google Sheets haven\'t got yet is sent first, then the app stops on this computer.',
          { title: 'Close Budget Tracker?', confirmLabel: 'Close app', destructive: false })) startClosing();
      }}>
      <Power className="size-3.5" /> Close app
    </Button>
  );
  // Same query UserSwitcher already runs, so this is a cache hit, not an
  // extra request - just used here to decide the nav's whole shape.
  const users = useQuery({ queryKey: ['users'], queryFn: () => api.listUsers() });
  const fromPhone = usePhoneInbox().data?.items.length ?? 0;
  const isAdmin = users.data?.some((u) => u.is_active && u.is_admin) ?? false;
  // admin isn't a financial profile - it never has transactions of its own,
  // so it gets only user management, not the rest of the app's nav.
  // Conflicts and Trash are listed only while they hold something (or are open).
  const here = useLocation().pathname;
  const syncStatus = useQuery({ queryKey: ['syncStatus'], queryFn: api.syncStatus, enabled: !isAdmin && !readOnly && has('conflicts') });
  const trash = useQuery({ queryKey: ['trash'], queryFn: api.listTrash, enabled: !isAdmin && !readOnly && has('trash') });
  const counts = { conflicts: syncStatus.data?.conflicts ?? 0, trash: trash.data?.length ?? 0 };
  const links = (isAdmin ? ADMIN_LINKS : LINKS).filter((l) => (!l.feature || has(l.feature))
    && (!l.onlyWhenAny || counts[l.onlyWhenAny] > 0 || here === l.to));
  const active = users.data?.find((u) => u.is_active);
  const profileColor = useProfileColors().active;
  const link = (l: NavItem) => (
    <NavLink
      key={l.to}
      to={l.to}
      end={l.end}
      onClick={onNavigate}
      className={({ isActive }) =>
        cn(
          'flex items-center gap-2.5 rounded-md px-3 py-2 text-sm font-medium transition-colors',
          isActive
            ? 'nav-active bg-accent text-accent-foreground'
            : 'text-muted-foreground hover:bg-accent/60 hover:text-foreground',
        )
      }
    >
      <l.icon className="size-4 shrink-0" />
      {l.label}
      {l.to === '/phone' && fromPhone > 0 && (
        <span className="ml-auto rounded-full bg-primary px-1.5 text-xs text-primary-foreground tabular-nums">{fromPhone}</span>
      )}
      {l.onlyWhenAny && counts[l.onlyWhenAny] > 0 && (
        <span className={cn('ml-auto rounded-full px-1.5 text-xs tabular-nums',
          l.onlyWhenAny === 'conflicts' ? 'bg-destructive text-white' : 'bg-muted text-muted-foreground')}>{counts[l.onlyWhenAny]}</span>
      )}
    </NavLink>
  );
  const heading = 'flex items-center gap-1.5 px-3 pb-1 pt-3 text-[10px] font-medium uppercase tracking-wider text-muted-foreground';
  const ofProfile = links.filter((l) => !l.account && !l.tool);
  const tools = links.filter((l) => !l.account && l.tool);
  const ofAccount = links.filter((l) => l.account);

  return (
    <>
      <nav className="flex flex-1 flex-col gap-0.5 overflow-y-auto px-3">
        {isAdmin || !active ? links.map(link) : <>
          <div className={cn(heading, 'pt-0')}>
            {profileColor && <span className="size-2 rounded-full" style={{ background: profileColor }} />}
            <span className="truncate">{active.username}</span>
          </div>
          {ofProfile.filter((l) => l.to !== '/settings').map(link)}
          {tools.length > 0 && <>
            <div className={heading}>Tools</div>
            {tools.map(link)}
          </>}
          {/* Settings after the tools, set apart: it isn't one. */}
          {tools.length > 0 && <div className="mx-3 my-1.5 border-t" />}
          {ofProfile.filter((l) => l.to === '/settings').map(link)}
          {ofAccount.length > 0 && <>
            <div className={heading}><span className="truncate">{active.account ? `${active.account} · account` : 'Across profiles'}</span></div>
            {ofAccount.map(link)}
          </>}
        </>}
        {/* Static pages from frontend/public/docs, not React routes - a plain
            full-page link (not a NavLink) so the SPA router doesn't swallow the URL;
            it opens in the same tab, and the docs' "← App" link comes back. Admin
            only: the server refuses /docs and its live endpoints otherwise. */}
        {isAdmin && has('docs') && (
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
        {!readOnly && <UpdateNotice />}
        <UserSwitcher />
        {!isAdmin && !readOnly && <SyncStatusWidget />}
        {isAdmin && !readOnly && <BackupNudge />}
        {/* Lined up with the sync line above: -ml-2 takes back the button's padding. */}
        <div className="-mb-1 -ml-2 flex items-center gap-1 empty:hidden">
          {canClose && closeApp}
          {/* On a phone the theme button leaves the crowded top bar for here. */}
          <span className="ml-auto md:hidden"><ModeToggle /></span>
        </div>
      </div>
      {closeDialog}
    </>
  );
}

const BRAND = (
  <>
    <img src={`${import.meta.env.BASE_URL}favicon.svg?v=2`} alt="" className="size-6 shrink-0 rounded-md" />
    Budget Tracker
    <Version />
  </>
);

// A fixed sidebar from md up; below that a top bar whose menu button opens
// the same content as a drawer (a 240px sidebar leaves a phone no room).
export function NavBar() {
  const [open, setOpen] = useState(false);
  // The open profile's colour, washed into the sidebar (index.css .profile-tint).
  const tint = useProfileColors().active;
  const tinted = tint ? { className: 'profile-tint', style: { '--profile': tint } as React.CSSProperties } : { className: '', style: undefined };

  return (
    <>
      <header className="fixed inset-x-0 top-0 z-30 flex h-14 items-center gap-2 border-b bg-card px-3 text-[15px] font-semibold md:hidden">
        <Sheet open={open} onOpenChange={setOpen}>
          <SheetTrigger asChild>
            <Button variant="ghost" size="icon" aria-label="Open menu"><Menu className="size-5" /></Button>
          </SheetTrigger>
          <SheetContent side="left" className={cn('w-64 gap-0 bg-card p-0', tinted.className)} style={tinted.style}>
            <SheetTitle className="flex items-center gap-2 px-5 py-4 text-[15px] font-semibold">{BRAND}</SheetTitle>
            <SheetDescription className="sr-only">Pages and profile switcher</SheetDescription>
            <NavContent onNavigate={() => setOpen(false)} />
          </SheetContent>
        </Sheet>
        {/* No version here: with the buttons on the right a phone has no room
            for it. The menu shows it. */}
        <img src={`${import.meta.env.BASE_URL}favicon.svg?v=2`} alt="" className="size-6 shrink-0 rounded-md" />
        <span className="truncate">Budget Tracker</span>
      </header>
      <aside aria-label="Menu" className={cn('sticky top-0 hidden h-screen w-60 shrink-0 flex-col border-r bg-card/80 backdrop-blur supports-backdrop-filter:bg-card/60 md:flex', tinted.className)}
        style={tinted.style}>
        <div className="flex items-center gap-2 px-5 py-4 text-[15px] font-semibold">{BRAND}</div>
        <NavContent />
      </aside>
    </>
  );
}
