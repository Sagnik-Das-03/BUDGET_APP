import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { Plus, User as UserIcon } from 'lucide-react';
import { api, request } from '../lib/api';
import { useCapabilities } from '../lib/useCapabilities';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Checkbox } from '@/components/ui/checkbox';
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
function DesktopUserSwitcher() {
  const queryClient = useQueryClient();
  const users = useQuery({ queryKey: ['users'], queryFn: () => api.listUsers() });
  // 401 just means "no account logged in yet this session" - not worth
  // retrying, and NOT an error state for the rest of this component.
  const accountMe = useQuery({ queryKey: ['accountMe'], queryFn: () => api.accountMe(), retry: false });
  const [creating, setCreating] = useState(false);
  const [newUsername, setNewUsername] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [adminPassword, setAdminPassword] = useState('');
  const [seedDemo, setSeedDemo] = useState(false);

  // Holds a tenant that needs a password prompt before switching - either
  // its OWN (account-less, e.g. admin) or, for a tenant that belongs to an
  // Account not yet logged into this session, that account's login
  // password instead (switching then needs no further per-tenant password
  // at all - see app/api/users.py's activate_user).
  const [pendingTenant, setPendingTenant] = useState<{ username: string; account: string | null } | null>(null);
  const [switchPassword, setSwitchPassword] = useState('');
  const [switchError, setSwitchError] = useState<string | null>(null);
  const [switching, setSwitching] = useState(false);

  async function doActivate(username: string, password?: string) {
    setSwitching(true);
    setSwitchError(null);
    try {
      await api.activateUser(username, password);
      window.location.reload();
    } catch (e) {
      setSwitchError((e as Error).message || 'Could not switch');
      setSwitching(false);
    }
  }

  async function doAccountLoginThenActivate(account: string, username: string, password: string) {
    setSwitching(true);
    setSwitchError(null);
    try {
      await api.accountLogin(account, password);
      await api.activateUser(username);
      window.location.reload();
    } catch (e) {
      setSwitchError((e as Error).message || 'Could not switch');
      setSwitching(false);
    }
  }

  const create = useMutation({
    mutationFn: () => api.createUser({
      username: newUsername.trim(), password: newPassword, seedDemoData: seedDemo,
      adminPassword: adminPassword || undefined,
    }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['users'] });
      setCreating(false);
      setNewUsername('');
      setNewPassword('');
      setAdminPassword('');
      setSeedDemo(false);
    },
  });

  const active = users.data?.find((u) => u.is_active)?.username ?? '';

  function selectUser(username: string) {
    if (username === active) return;
    const target = users.data?.find((u) => u.username === username);
    if (!target) return;
    setSwitchError(null);
    if (target.account) {
      // Already logged into THIS tenant's account earlier this session?
      // Switch straight through - no per-tenant password exists anymore.
      if (accountMe.data?.username === target.account) {
        doActivate(username);
      } else {
        setPendingTenant({ username, account: target.account });
        setSwitchPassword('');
      }
    } else if (target.has_password) {
      setPendingTenant({ username, account: null });
      setSwitchPassword('');
    } else {
      doActivate(username);
    }
  }

  function submitPending() {
    if (!pendingTenant) return;
    if (pendingTenant.account) {
      doAccountLoginThenActivate(pendingTenant.account, pendingTenant.username, switchPassword);
    } else {
      doActivate(pendingTenant.username, switchPassword);
    }
  }

  return (
    <div className="flex flex-col gap-1.5">
      {active && (
        <p className="truncate text-xs text-muted-foreground">
          Welcome, <span className="font-medium text-foreground">{active}</span>
        </p>
      )}
      <div className="flex items-center gap-1.5">
        <UserIcon className="size-3.5 shrink-0 text-muted-foreground" />
        <Select value={active} onValueChange={selectUser} disabled={switching}>
          <SelectTrigger size="sm" className="h-7 flex-1 text-xs"><SelectValue /></SelectTrigger>
          <SelectContent>
            {(users.data ?? []).map((u) => <SelectItem key={u.username} value={u.username}>{u.username}</SelectItem>)}
          </SelectContent>
        </Select>
        <Button variant="ghost" size="icon" className="size-7 shrink-0" aria-label="New user" onClick={() => setCreating((c) => !c)}>
          <Plus className="size-3.5" />
        </Button>
      </div>

      {pendingTenant && (
        <div className="flex flex-col gap-1.5 rounded-md border p-2">
          <p className="text-xs text-muted-foreground">
            {pendingTenant.account ? `Log in to account "${pendingTenant.account}"` : `Password for ${pendingTenant.username}`}
          </p>
          <Input
            type="password"
            className="h-7 text-xs"
            autoFocus
            value={switchPassword}
            onChange={(e) => setSwitchPassword(e.target.value)}
            onKeyDown={(e) => { if (e.key === 'Enter') submitPending(); }}
          />
          <div className="flex gap-1.5">
            <Button size="sm" className="h-7 flex-1 text-xs" disabled={switching} onClick={submitPending}>
              Switch
            </Button>
            <Button size="sm" variant="ghost" className="h-7 text-xs" onClick={() => { setPendingTenant(null); setSwitchError(null); }}>
              Cancel
            </Button>
          </div>
          {switchError && <p className="text-xs text-destructive">{switchError}</p>}
        </div>
      )}

      {creating && (
        <div className="flex flex-col gap-1.5 rounded-md border p-2">
          <Input
            className="h-7 text-xs"
            placeholder="Username"
            value={newUsername}
            onChange={(e) => setNewUsername(e.target.value)}
          />
          <Input
            type="password"
            className="h-7 text-xs"
            placeholder="Password"
            value={newPassword}
            onChange={(e) => setNewPassword(e.target.value)}
          />
          <Input
            type="password"
            className="h-7 text-xs"
            placeholder="Admin password (only if one is set)"
            value={adminPassword}
            onChange={(e) => setAdminPassword(e.target.value)}
          />
          <label className="flex items-center gap-1.5 text-xs text-muted-foreground">
            <Checkbox checked={seedDemo} onCheckedChange={(c) => setSeedDemo(c === true)} className="size-3.5" />
            Fill with demo data
          </label>
          <Button
            size="sm" className="h-7 text-xs"
            disabled={!newUsername.trim() || newPassword.length < 4 || create.isPending}
            onClick={() => create.mutate()}
          >
            Create user
          </Button>
          {create.isError && <p className="text-xs text-destructive">{(create.error as Error).message}</p>}
        </div>
      )}
    </div>
  );
}

export function UserSwitcher() {
  const { readOnly, loaded } = useCapabilities();
  if (!loaded) return null;
  return readOnly ? <ReadOnlyUserSwitcher /> : <DesktopUserSwitcher />;
}
