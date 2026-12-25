import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { ArrowLeftRight, Check, ChevronsUpDown, LogOut, Plus, Search, Settings2, User as UserIcon } from 'lucide-react';
import { api } from '../lib/api';
import { useCapabilities } from '../lib/useCapabilities';
import { SheetLink } from './SheetLink';
import { NewTabLink } from './NewTabLink';
import { useProfileColors } from '../lib/useProfileColors';
import { cn } from '@/lib/utils';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover';

// Switching users means switching to a completely different SQLite file on
// the backend - every piece of client state (React Query cache, and every
// component's own local state) is scoped to whichever user was active when
// it was created, so a full reload is the only way to guarantee none of the
// previous user's data lingers on screen after the switch.
//
// The logged-in account's profiles, one click each, and nothing about other
// accounts: a list of them would grow with every account. "Switch account"
// opens the login page (which also has admin). Profiles not in an account
// (older ones) are listed below, each with its own password.
//
// The phone's read-only host answers the same endpoints, per browser, so the
// only difference here is logging out: it closes the open profile too.
const SEARCH_FROM = 9; // more profiles than this: a search box over the list

export function UserSwitcher() {
  const navigate = useNavigate();
  const { readOnly, has } = useCapabilities();
  const users = useQuery({ queryKey: ['users'], queryFn: () => api.listUsers() });
  // 401 just means "no account logged in yet this session" - not an error here.
  const accountMe = useQuery({ queryKey: ['accountMe'], queryFn: () => api.accountMe(), retry: false });
  const account = accountMe.data?.username ?? null;

  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');
  // Which profiles have a Sheet to open; the phone doesn't sync them.
  const sheets = useQuery({ queryKey: ['accountSync'], queryFn: api.accountSync, enabled: open && !readOnly && !!account });
  const [pendingTenantPw, setPendingTenantPw] = useState<string | null>(null);
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function doActivate(username: string, pw?: string) {
    setBusy(true);
    setError(null);
    try {
      await api.activateUser(username, pw);
      window.location.reload();
    } catch (e) {
      setError((e as Error).message || 'Could not switch');
      setBusy(false);
    }
  }

  async function doLogout() {
    await api.accountLogout();
    window.location.href = '/login';
  }

  function go(path: string) {
    setOpen(false);
    navigate(path);
  }

  function toggleStandaloneTenant(u: { username: string; has_password: boolean }) {
    setPassword('');
    setError(null);
    if (pendingTenantPw === u.username) setPendingTenantPw(null);
    else if (u.has_password) setPendingTenantPw(u.username);
    else doActivate(u.username);
  }

  const activeTenant = users.data?.find((u) => u.is_active);
  const { colorOf, active: activeColor } = useProfileColors();
  const tint = (color?: string) => (color ? ({ '--profile': color } as React.CSSProperties) : undefined);
  const tagsOf = (name: string) => users.data?.find((u) => u.username === name)?.tags ?? [];
  const tenants = accountMe.data?.tenants ?? [];
  const shown = tenants.filter((t) => t.username.toLowerCase().includes(query.trim().toLowerCase()));
  const standaloneTenants = (users.data ?? []).filter((u) => !u.account && !u.is_admin);
  const row = 'flex w-full items-center gap-1.5 rounded px-2 py-1.5 text-left text-xs text-muted-foreground hover:bg-accent/50 hover:text-foreground';

  return (
    <Popover open={open} onOpenChange={(o) => { setOpen(o); if (!o) { setQuery(''); setPendingTenantPw(null); setError(null); } }}>
      <PopoverTrigger asChild>
        <button
          type="button"
          className={cn('flex w-full items-center gap-2 rounded-md border px-2 py-1.5 text-left text-xs hover:bg-accent/50',
            activeColor && 'profile-tint-card')}
          style={tint(activeColor)}
        >
          <UserIcon className="size-3.5 shrink-0 text-muted-foreground" />
          <span className="min-w-0 flex-1">
            {activeTenant?.account && (
              <span className="block truncate text-[10px] text-muted-foreground">{activeTenant.account}</span>
            )}
            <span className="block truncate font-medium">{activeTenant?.username ?? 'Select profile'}</span>
            {activeTenant && activeTenant.tags.length > 0 && (
              <span className="mt-0.5 flex flex-wrap gap-1">
                {activeTenant.tags.map((t) => (
                  <Badge key={t} variant="outline" className="h-4 px-1.5 text-[9px] font-normal">{t}</Badge>
                ))}
              </span>
            )}
          </span>
          <ChevronsUpDown className="size-3.5 shrink-0 text-muted-foreground" />
        </button>
      </PopoverTrigger>
      <PopoverContent className="w-64 p-2" align="start" side="top">
        <div className="flex flex-col gap-0.5">
          {account && <>
            <div className="flex items-center justify-between px-2 pb-1 pt-0.5">
              <span className="truncate text-xs text-muted-foreground">{account}</span>
              {has('account_settings') && (
                <Link to="/account-settings" onClick={() => setOpen(false)} title={`${account}'s settings`}
                  className="flex items-center gap-1 rounded px-1 text-[11px] text-muted-foreground hover:text-foreground">
                  <Settings2 className="size-3" />Account settings
                </Link>
              )}
            </div>
            {tenants.length >= SEARCH_FROM && (
              <div className="relative mb-1">
                <Search className="absolute left-2 top-1/2 size-3 -translate-y-1/2 text-muted-foreground" />
                <Input autoFocus value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Find a profile"
                  aria-label="Find a profile" className="h-7 pl-6 text-xs" />
              </div>
            )}
            {tenants.length === 0 && <p className="px-2 py-1 text-xs italic text-muted-foreground">No profiles yet.</p>}
            <div className="flex max-h-72 flex-col gap-0.5 overflow-y-auto">
            {shown.map((t) => {
              const sheet = sheets.data?.find((s) => s.name === t.username)?.spreadsheet_id;
              const tags = tagsOf(t.username);
              return (
                <div key={t.username} className="profile-tint-row flex items-center gap-1 rounded" style={tint(colorOf(t.username))}>
                  <button
                    type="button" disabled={busy}
                    className="flex min-w-0 flex-1 items-center gap-1.5 rounded px-2 py-1.5 text-left text-xs hover:bg-accent/50 disabled:opacity-50"
                    onClick={() => (t.is_active ? setOpen(false) : doActivate(t.username))}
                  >
                    <span className="size-2 shrink-0 rounded-full" style={{ background: colorOf(t.username) }} />
                    <span className="truncate">{t.username}</span>
                    {tags[0] && <Badge variant="outline" className="h-4 px-1.5 text-[9px] font-normal">{tags[0]}</Badge>}
                    {t.is_active && <Check className="ml-auto size-3 shrink-0 text-muted-foreground" />}
                  </button>
                  {!t.is_active && <NewTabLink profile={t.username} />}
                  {sheet && <SheetLink id={sheet} profile={t.username} />}
                </div>
              );
            })}
            </div>
            {query && shown.length === 0 && <p className="px-2 py-1 text-xs text-muted-foreground">No profile matches.</p>}
            {!readOnly && has('account_settings') && (
              <button type="button" className={row} onClick={() => go('/account-settings')}>
                <Plus className="size-3" />Add a profile
              </button>
            )}
            {error && <p className="px-2 text-xs text-destructive">{error}</p>}
            <div className="my-1 border-t" />
          </>}

          {standaloneTenants.length > 0 && <>
            <p className="px-2 pt-0.5 text-[10px] text-muted-foreground">Not in an account</p>
            {standaloneTenants.map((u) => (
              <div key={u.username}>
                <button type="button" className="flex w-full items-center justify-between rounded px-2 py-1.5 text-xs hover:bg-accent/50"
                  onClick={() => toggleStandaloneTenant(u)}>
                  <span>{u.username}</span>
                  {u.is_active && <Check className="size-3 text-muted-foreground" />}
                </button>
                {pendingTenantPw === u.username && (
                  <div className="ml-2 mt-0.5 flex flex-col gap-1.5 border-l py-1 pl-2">
                    <Input type="password" className="h-7 text-xs" autoFocus placeholder="Password" value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      onKeyDown={(e) => { if (e.key === 'Enter') doActivate(u.username, password); }} />
                    <Button size="sm" className="h-7 text-xs" disabled={busy} onClick={() => doActivate(u.username, password)}>Switch</Button>
                    {error && <p className="text-xs text-destructive">{error}</p>}
                  </div>
                )}
              </div>
            ))}
            <div className="my-1 border-t" />
          </>}

          <button type="button" className={row} onClick={() => go('/login')}>
            <ArrowLeftRight className="size-3" />{account ? 'Switch account…' : 'Log in…'}
          </button>
          {account && (
            <button type="button" className={cn(row, 'hover:text-destructive')} onClick={doLogout}>
              <LogOut className="size-3" />Log out of {account}
            </button>
          )}
        </div>
      </PopoverContent>
    </Popover>
  );
}
