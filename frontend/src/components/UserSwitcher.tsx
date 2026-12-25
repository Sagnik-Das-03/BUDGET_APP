import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { Check, ChevronsUpDown, LogOut, Settings2, User as UserIcon } from 'lucide-react';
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
// Account-first: the picker lists Accounts (plus any account-less tenant,
// i.e. admin) - not raw profile names - since switching between PROFILES
// only makes sense once you're logged into the Account that owns them (see
// app/api/users.py's activate_user, which gates an account-owned tenant by
// that login, not a per-tenant password anymore). Each account row expands
// independently - picking a DIFFERENT account than the one currently logged
// in just shows ITS OWN password field right there, no need to log out of
// the first one before trying another (logging into the new one simply
// overwrites the session cookie); an explicit "Log out" link is there too,
// for leaving no account logged in on a shared computer.
//
// The phone's read-only host answers the same endpoints, per browser, so the
// only difference here is logging out: it closes the open profile too.
export function UserSwitcher() {
  const queryClient = useQueryClient();
  const { readOnly, has } = useCapabilities();
  const users = useQuery({ queryKey: ['users'], queryFn: () => api.listUsers() });
  const loginAccounts = useQuery({ queryKey: ['loginAccounts'], queryFn: () => api.listLoginAccounts() });
  // 401 just means "no account logged in yet this session" - not worth
  // retrying, and NOT an error state for the rest of this component.
  const accountMe = useQuery({ queryKey: ['accountMe'], queryFn: () => api.accountMe(), retry: false });

  const [open, setOpen] = useState(false);
  // Which account's row is expanded - independent of which account (if any)
  // is actually logged in, so picking a different one than the current
  // session always just shows ITS OWN password field, never blocked by the
  // other login.
  const [expandedAccount, setExpandedAccount] = useState<string | null>(null);
  // Which profiles have a Sheet to open; the phone doesn't sync them.
  const sheets = useQuery({ queryKey: ['accountSync'], queryFn: api.accountSync, enabled: open && !readOnly && !!accountMe.data });
  const [pendingTenantPw, setPendingTenantPw] = useState<string | null>(null);
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  function resetForms() {
    setPassword('');
    setError(null);
  }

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

  async function doAccountLogin(account: string) {
    setBusy(true);
    setError(null);
    try {
      await api.accountLogin(account, password);
      await queryClient.invalidateQueries({ queryKey: ['accountMe'] });
      resetForms();
      setBusy(false);
    } catch (e) {
      setError((e as Error).message || 'Could not log in');
      setBusy(false);
    }
  }

  async function doLogout(account: string) {
    await api.accountLogout();
    if (readOnly) {
      window.location.href = '/login';
      return;
    }
    queryClient.setQueryData(['accountMe'], undefined);
    queryClient.invalidateQueries({ queryKey: ['accountMe'] });
    if (expandedAccount === account) setExpandedAccount(null);
  }

  function toggleAccount(account: string) {
    resetForms();
    setPendingTenantPw(null);
    setExpandedAccount((prev) => (prev === account ? null : account));
  }

  function toggleStandaloneTenant(u: { username: string; has_password: boolean }) {
    resetForms();
    setExpandedAccount(null);
    if (pendingTenantPw === u.username) {
      setPendingTenantPw(null);
    } else if (u.has_password) {
      setPendingTenantPw(u.username);
    } else {
      doActivate(u.username);
    }
  }

  const activeTenant = users.data?.find((u) => u.is_active);
  const { colorOf, active: activeColor } = useProfileColors();
  const tint = (color?: string) => (color ? ({ '--profile': color } as React.CSSProperties) : undefined);
  const standaloneTenants = (users.data ?? []).filter((u) => !u.account);

  return (
    <Popover open={open} onOpenChange={(o) => { setOpen(o); if (!o) { resetForms(); setExpandedAccount(null); setPendingTenantPw(null); } }}>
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
          {(loginAccounts.data ?? []).map((a) => {
            const isLoggedIn = accountMe.data?.username === a.username;
            const isExpanded = expandedAccount === a.username;
            return (
              <div key={a.username}>
                <div className="flex items-center gap-0.5">
                  <button
                    type="button"
                    className="flex min-w-0 flex-1 items-center justify-between rounded px-2 py-1.5 text-xs hover:bg-accent/50"
                    onClick={() => toggleAccount(a.username)}
                  >
                    <span className="font-medium">{a.username}</span>
                    {isLoggedIn && <Badge variant="outline" className="h-4 px-1.5 text-[9px] font-normal">logged in</Badge>}
                  </button>
                  {isLoggedIn && has('account_settings') && (
                    <Link to="/account-settings" onClick={() => setOpen(false)} title={`${a.username}'s settings`}
                      aria-label={`${a.username}'s settings`}
                      className="rounded p-1 text-muted-foreground hover:bg-accent/50 hover:text-foreground">
                      <Settings2 className="size-3.5" />
                    </Link>
                  )}
                </div>
                {isExpanded && (
                  <div className="ml-2 mt-0.5 flex flex-col gap-1 border-l py-1 pl-2">
                    {isLoggedIn ? (
                      <>
                        {(accountMe.data?.tenants ?? []).length === 0 ? (
                          <p className="text-xs italic text-muted-foreground">No profiles yet - add one on the Account page.</p>
                        ) : (
                          accountMe.data!.tenants.map((t) => {
                            const sheet = sheets.data?.find((s) => s.name === t.username)?.spreadsheet_id;
                            return (
                              <div key={t.username} className="profile-tint-row flex items-center gap-1 rounded" style={tint(colorOf(t.username))}>
                                <button
                                  type="button"
                                  disabled={busy}
                                  className="flex min-w-0 flex-1 items-center justify-between gap-1 rounded px-1.5 py-1 text-left text-xs hover:bg-accent/50 disabled:opacity-50"
                                  onClick={() => doActivate(t.username)}
                                >
                                  <span className="truncate">{t.username}</span>
                                  {t.is_active && <Check className="size-3 shrink-0 text-muted-foreground" />}
                                </button>
                                {!t.is_active && <NewTabLink profile={t.username} />}
                                {sheet && <SheetLink id={sheet} profile={t.username} />}
                              </div>
                            );
                          })
                        )}
                        <button
                          type="button"
                          className="flex items-center gap-1.5 px-1.5 py-1 text-left text-xs text-muted-foreground hover:text-destructive"
                          onClick={() => doLogout(a.username)}
                        >
                          <LogOut className="size-3" />Log out of {a.username}
                        </button>
                      </>
                    ) : (
                      <div className="flex flex-col gap-1.5">
                        <Input
                          type="password"
                          className="h-7 text-xs"
                          autoFocus
                          placeholder="Password"
                          value={password}
                          onChange={(e) => setPassword(e.target.value)}
                          onKeyDown={(e) => { if (e.key === 'Enter') doAccountLogin(a.username); }}
                        />
                        <Button size="sm" className="h-7 text-xs" disabled={busy} onClick={() => doAccountLogin(a.username)}>
                          Log in
                        </Button>
                      </div>
                    )}
                    {error && <p className="text-xs text-destructive">{error}</p>}
                  </div>
                )}
              </div>
            );
          })}

          {standaloneTenants.map((u) => (
            <div key={u.username}>
              <button
                type="button"
                className="flex w-full items-center justify-between rounded px-2 py-1.5 text-xs hover:bg-accent/50"
                onClick={() => toggleStandaloneTenant(u)}
              >
                <span className="font-medium">{u.username}</span>
                {u.is_active && <Check className="size-3 text-muted-foreground" />}
              </button>
              {pendingTenantPw === u.username && (
                <div className="ml-2 mt-0.5 flex flex-col gap-1.5 border-l py-1 pl-2">
                  <Input
                    type="password"
                    className="h-7 text-xs"
                    autoFocus
                    placeholder="Password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    onKeyDown={(e) => { if (e.key === 'Enter') doActivate(u.username, password); }}
                  />
                  <Button size="sm" className="h-7 text-xs" disabled={busy} onClick={() => doActivate(u.username, password)}>
                    Switch
                  </Button>
                  {error && <p className="text-xs text-destructive">{error}</p>}
                </div>
              )}
            </div>
          ))}
        </div>
      </PopoverContent>
    </Popover>
  );
}
