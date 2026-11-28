import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { Check, ChevronsUpDown, LogOut, User as UserIcon } from 'lucide-react';
import { api, request } from '../lib/api';
import { useCapabilities } from '../lib/useCapabilities';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';

// The Android host (see android/app/src/main/python/server.py's
// _install_viewer_routes) publishes each viewer's desktop password hash
// through the manifest (backend/app/sync/reports.py's
// regenerate_viewer_manifest) - without checking it here too, the single
// shared LAN password would be the only thing standing between anyone on
// the Wi-Fi and EVERY viewer's data, not just the ones with their own
// password. GET even for the switch itself, since the read-only middleware
// blocks every other HTTP method on this server and picking who to view
// isn't a write worth an exception for. Kept as a separate, much simpler
// branch rather than teaching the desktop flow below about a user shape it
// doesn't have.
function ReadOnlyUserSwitcher() {
  const queryClient = useQueryClient();
  const users = useQuery({
    queryKey: ['users'], queryFn: () => request<{ name: string; has_password: boolean }[]>('/users'),
  });
  const active = useQuery({
    queryKey: ['activeUser'], queryFn: () => request<{ name: string }>('/api/active_user'),
    retry: false, // a 404 here just means "nobody active yet" - not worth retrying
  });

  const [pendingName, setPendingName] = useState<string | null>(null);
  const [switchPassword, setSwitchPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [switching, setSwitching] = useState(false);

  if (!users.data || users.data.length <= 1) return null;

  async function doSwitch(name: string, password: string) {
    setSwitching(true);
    setError(null);
    try {
      await request(`/api/active_user/${encodeURIComponent(name)}${password ? `?password=${encodeURIComponent(password)}` : ''}`);
      queryClient.invalidateQueries();
      setPendingName(null);
      setSwitchPassword('');
    } catch (e) {
      setError((e as Error).message || 'Could not switch');
    } finally {
      setSwitching(false);
    }
  }

  function select(name: string) {
    const target = users.data?.find((u) => u.name === name);
    setError(null);
    if (target?.has_password) {
      setPendingName(name);
      setSwitchPassword('');
    } else {
      doSwitch(name, '');
    }
  }

  return (
    <div className="flex flex-col gap-1.5">
      <div className="flex items-center gap-1.5">
        <UserIcon className="size-3.5 shrink-0 text-muted-foreground" />
        <Select value={active.data?.name} onValueChange={select}>
          <SelectTrigger size="sm" className="h-7 flex-1 text-xs"><SelectValue placeholder="Select a viewer" /></SelectTrigger>
          <SelectContent>
            {users.data.map((u) => <SelectItem key={u.name} value={u.name}>{u.name}</SelectItem>)}
          </SelectContent>
        </Select>
      </div>
      {pendingName && (
        <div className="flex flex-col gap-1.5 rounded-md border p-2">
          <p className="text-xs text-muted-foreground">Password for {pendingName}</p>
          <Input
            type="password"
            className="h-7 text-xs"
            autoFocus
            value={switchPassword}
            onChange={(e) => setSwitchPassword(e.target.value)}
            onKeyDown={(e) => { if (e.key === 'Enter') doSwitch(pendingName, switchPassword); }}
          />
          <div className="flex gap-1.5">
            <Button size="sm" className="h-7 flex-1 text-xs" disabled={switching} onClick={() => doSwitch(pendingName, switchPassword)}>
              Switch
            </Button>
            <Button size="sm" variant="ghost" className="h-7 text-xs" onClick={() => { setPendingName(null); setError(null); }}>
              Cancel
            </Button>
          </div>
        </div>
      )}
      {error && <p className="text-xs text-destructive">{error}</p>}
    </div>
  );
}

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
function DesktopUserSwitcher() {
  const queryClient = useQueryClient();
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
  const standaloneTenants = (users.data ?? []).filter((u) => !u.account);

  return (
    <Popover open={open} onOpenChange={(o) => { setOpen(o); if (!o) { resetForms(); setExpandedAccount(null); setPendingTenantPw(null); } }}>
      <PopoverTrigger asChild>
        <button
          type="button"
          className="flex w-full items-center gap-2 rounded-md border px-2 py-1.5 text-left text-xs hover:bg-accent/50"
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
                <button
                  type="button"
                  className="flex w-full items-center justify-between rounded px-2 py-1.5 text-xs hover:bg-accent/50"
                  onClick={() => toggleAccount(a.username)}
                >
                  <span className="font-medium">{a.username}</span>
                  {isLoggedIn && <Badge variant="outline" className="h-4 px-1.5 text-[9px] font-normal">logged in</Badge>}
                </button>
                {isExpanded && (
                  <div className="ml-2 mt-0.5 flex flex-col gap-1 border-l py-1 pl-2">
                    {isLoggedIn ? (
                      <>
                        {(accountMe.data?.tenants ?? []).length === 0 ? (
                          <p className="text-xs italic text-muted-foreground">No profiles yet - add one from Settings.</p>
                        ) : (
                          accountMe.data!.tenants.map((t) => (
                            <button
                              key={t.username}
                              type="button"
                              disabled={busy}
                              className="flex items-center justify-between rounded px-1.5 py-1 text-left text-xs hover:bg-accent/50 disabled:opacity-50"
                              onClick={() => doActivate(t.username)}
                            >
                              <span>{t.username}</span>
                              {t.is_active && <Check className="size-3 text-muted-foreground" />}
                            </button>
                          ))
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

export function UserSwitcher() {
  const { readOnly, loaded } = useCapabilities();
  if (!loaded) return null;
  return readOnly ? <ReadOnlyUserSwitcher /> : <DesktopUserSwitcher />;
}
