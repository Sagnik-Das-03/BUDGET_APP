import { AiModelsCard } from '../components/AiModelsCard';
import { BackupCard } from '../components/BackupCard';
import { SpeedCard } from '../components/SpeedCard';
import { WifiSharingCard } from '../components/WifiSharingCard';
import { GoogleClientCard, GoogleWaysInfo, WayBadge, WayTag } from '../components/GoogleSignIn';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { Check, Folder, FolderTree, Gauge, HardDrive, KeyRound, List, Loader2, Lock, Pencil, Sparkles, Trash2, User, Users, Wifi, X, type LucideIcon } from 'lucide-react';
import { useSearchParams } from 'react-router-dom';
import { cn } from '@/lib/utils';
import { api } from '../lib/api';
import { useCapabilities } from '../lib/useCapabilities';
import { useConfirmDialog } from '../lib/useConfirmDialog';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { TwoStepCard } from '@/components/TwoStep';
import { Label } from '@/components/ui/label';
import { Card } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group';

function fmtBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / (1024 * 1024)).toFixed(2)} MB`;
}

// Reachable at /admin regardless of which profile is active - the actual
// gate is the admin account's password (see backend _require_admin), which
// this page asks for once and reuses for every create/delete in the same
// visit, rather than re-prompting per action. admin has no Settings link of
// its own (it's not a financial profile), so its own password control lives
// here instead.
type AdminTab = 'accounts' | 'google' | 'backups' | 'wifi' | 'ai' | 'speed' | 'security';

export function Admin() {
  const { readOnly, has } = useCapabilities();
  const [params, setParams] = useSearchParams();
  const tabs: { id: AdminTab; label: string; icon: LucideIcon }[] = [
    { id: 'accounts', label: 'Accounts', icon: Users },
    ...(has('google_signin') ? [{ id: 'google' as const, label: 'Google sign-in', icon: KeyRound }] : []),
    { id: 'backups', label: 'Backups', icon: HardDrive },
    { id: 'wifi', label: 'Wi-Fi sharing', icon: Wifi },
    ...(has('ai') ? [{ id: 'ai' as const, label: 'AI models', icon: Sparkles }] : []),
    { id: 'speed', label: 'Speed and errors', icon: Gauge },
    { id: 'security', label: 'Admin password', icon: Lock },
  ];
  const asked = params.get('tab') as AdminTab | null;
  const tab: AdminTab = readOnly ? 'accounts' : tabs.find((t) => t.id === asked)?.id ?? 'accounts';
  const setTab = (id: AdminTab) => setParams(id === 'accounts' ? {} : { tab: id }, { replace: true });
  const queryClient = useQueryClient();
  const { confirm, confirmPassword, dialog } = useConfirmDialog();
  const stats = useQuery({ queryKey: ['userStats'], queryFn: () => api.getUserStats() });
  const loginAccounts = useQuery({ queryKey: ['loginAccounts'], queryFn: () => api.listLoginAccounts() });
  const trashedAccounts = useQuery({
    queryKey: ['loginAccounts', 'trash'], queryFn: () => api.listLoginAccounts(true),
    select: (all) => all.filter((a) => a.deleted_at),
  });
  const [treeViewMode, setTreeViewMode] = useState<'tree' | 'list'>('tree');

  const [newAccountUsername, setNewAccountUsername] = useState('');
  const [newAccountGoogle, setNewAccountGoogle] = useState<'key' | 'signin'>('key');
  // Shared with the Google sign-in card: uploading there turns the choice on here at once.
  const googleClient = useQuery({ queryKey: ['googleClient'], queryFn: api.googleClient, enabled: has('google_signin') && !readOnly });

  const [currentAdminPw, setCurrentAdminPw] = useState('');
  const [nextAdminPw, setNextAdminPw] = useState('');

  const [renamingAccount, setRenamingAccount] = useState<string | null>(null);
  const [renameValue, setRenameValue] = useState('');

  function invalidateUserQueries() {
    queryClient.invalidateQueries({ queryKey: ['userStats'] });
    queryClient.invalidateQueries({ queryKey: ['users'] });
    queryClient.invalidateQueries({ queryKey: ['loginAccounts'] });
  }

  const deleteAccount = useMutation({
    mutationFn: ({ username, pw }: { username: string; pw?: string }) => api.deleteAccount(username, pw),
    onSuccess: invalidateUserQueries,
  });

  const restoreAccount = useMutation({
    mutationFn: ({ username, pw }: { username: string; pw?: string }) => api.restoreAccount(username, pw),
    onSuccess: invalidateUserQueries,
  });

  const permanentlyDeleteAccount = useMutation({
    mutationFn: ({ username, pw }: { username: string; pw?: string }) => api.deleteAccountPermanent(username, pw),
    onSuccess: invalidateUserQueries,
  });

  /** Confirms an admin action, asking for admin's password when one is set:
   *  the password (undefined when there is none), or null for Cancel. */
  async function authorize(message: string, options: { title: string; confirmLabel: string; destructive?: boolean }) {
    if (admin?.has_password) {
      const pw = await confirmPassword(`${message} Type the admin password to go ahead.`, options);
      return pw === null ? null : pw;
    }
    return (await confirm(message, options)) ? undefined : null;
  }

  async function handleDeleteAccount(username: string, profileCount: number) {
    const pw = await authorize(
      `Move account "${username}" (and its ${profileCount} profile${profileCount === 1 ? '' : 's'}) to the trash? ` +
      'Nothing is deleted - it can be restored from the trash at any time.',
      { title: 'Delete account', confirmLabel: 'Move to trash' },
    );
    if (pw !== null) deleteAccount.mutate({ username, pw });
  }

  async function handleRestoreAccount(username: string) {
    const pw = await authorize(`Restore account "${username}" and its profiles?`,
      { title: 'Restore account', confirmLabel: 'Restore', destructive: false });
    if (pw !== null) restoreAccount.mutate({ username, pw });
  }

  async function handlePermanentlyDeleteAccount(username: string, profileCount: number) {
    const pw = await authorize(
      `Permanently delete account "${username}" and all ${profileCount} of its profile${profileCount === 1 ? '' : 's'}? ` +
      'This cannot be undone - every transaction in each profile is gone for good.',
      { title: 'Permanently delete', confirmLabel: 'Delete forever' },
    );
    if (pw !== null) permanentlyDeleteAccount.mutate({ username, pw });
  }

  // A wrong password or a refusal, whichever action it came from, shown at the top of the tab.
  const accountError = (deleteAccount.error ?? restoreAccount.error ?? permanentlyDeleteAccount.error) as Error | null;

  async function handleCreateAccount() {
    const name = newAccountUsername.trim();
    const pw = admin?.has_password
      ? await authorize(`Create account "${name}"?`, { title: 'Create account', confirmLabel: 'Create', destructive: false })
      : undefined;
    if (pw !== null) createAccount.mutate(pw);
  }

  // Admin creates/renames ACCOUNTS only - adding or renaming a PROFILE under
  // one is that account's own job, once logged into it (see Settings),
  // not an admin action at all (see app/api/account_login.py).
  const createAccount = useMutation({
    mutationFn: (pw?: string) => api.createAccount(newAccountUsername.trim(), pw, newAccountGoogle),
    onSuccess: () => {
      invalidateUserQueries();
      setNewAccountUsername('');
      setNewAccountGoogle('key');
    },
  });

  const renameAccount = useMutation({
    mutationFn: ({ username, newUsername, pw }: { username: string; newUsername: string; pw?: string }) =>
      api.renameAccount(username, newUsername, pw),
    onSuccess: () => {
      invalidateUserQueries();
      setRenamingAccount(null);
    },
  });

  const admin = stats.data?.users.find((u) => u.is_admin);
  const changeAdminPw = useMutation({
    mutationFn: () => api.setUserPassword(admin!.username, nextAdminPw, currentAdminPw || undefined),
    onSuccess: () => {
      invalidateUserQueries();
      setCurrentAdminPw('');
      setNextAdminPw('');
    },
  });

  function startRenameAccount(username: string) {
    setRenamingAccount(username);
    setRenameValue(username);
    renameAccount.reset();
  }

  async function submitRenameAccount(username: string) {
    const newUsername = renameValue.trim();
    if (!newUsername || newUsername === username) {
      setRenamingAccount(null);
      return;
    }
    const pw = admin?.has_password
      ? await authorize(`Rename account "${username}" to "${newUsername}"?`, { title: 'Rename account', confirmLabel: 'Rename', destructive: false })
      : undefined;
    if (pw !== null) renameAccount.mutate({ username, newUsername, pw });
  }

  const users = stats.data?.users ?? [];
  const googleWay = new Map((loginAccounts.data ?? []).map((a) => [a.username, a.google ?? 'key'] as const));
  const phoneKey = new Set((loginAccounts.data ?? []).filter((a) => a.phone_key).map((a) => a.username));

  // One root per Account (even one with zero tenants yet), its own tenants
  // nested below it; any tenant with no account (today, just admin itself)
  // falls into its own "Standalone" group instead.
  const tenantsByAccount = new Map<string, typeof users>();
  for (const a of loginAccounts.data ?? []) tenantsByAccount.set(a.username, []);
  const standaloneTenants: typeof users = [];
  for (const u of users) {
    if (u.account) {
      if (!tenantsByAccount.has(u.account)) tenantsByAccount.set(u.account, []);
      tenantsByAccount.get(u.account)!.push(u);
    } else {
      standaloneTenants.push(u);
    }
  }

  return (
    <>
      <h1 className="text-2xl font-bold tracking-tight">Admin</h1>
      <p className="mb-6 mt-1 text-sm text-muted-foreground">
        {readOnly
          ? 'Every profile published to this phone. Creating, renaming and deleting happens in the main app.'
          : 'Manage user profiles - each one is a fully separate database, with its own (optional) Google Sheet.'}
      </p>

      <div className={cn(!readOnly && 'grid grid-cols-[auto_minmax(0,1fr)] items-start gap-3 sm:gap-6 lg:gap-8')}>
        {!readOnly && (
          <nav aria-label="Admin sections" className="sticky top-4 flex flex-col gap-0.5 rounded-xl border bg-card p-1.5 shadow-sm sm:w-52">
            {tabs.map((t) => (
              <button
                key={t.id} type="button" onClick={() => setTab(t.id)} aria-current={tab === t.id ? 'page' : undefined}
                title={t.label} aria-label={t.label}
                className={cn(
                  'flex shrink-0 items-center gap-2.5 rounded-md px-3 py-2 text-left text-sm transition-colors',
                  tab === t.id ? 'bg-accent font-medium text-accent-foreground' : 'text-muted-foreground hover:bg-accent hover:text-foreground',
                )}
              >
                <t.icon className="size-4 shrink-0" aria-hidden="true" /><span className="hidden sm:inline">{t.label}</span>
              </button>
            ))}
          </nav>
        )}
        <div className="min-w-0">
      {tab === 'accounts' && <>
      {accountError && (
        <p role="alert" className="mb-4 rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-sm text-destructive">
          {accountError.message}
        </p>
      )}
      {stats.data && (
        <div className="mb-6 grid grid-cols-2 gap-3 sm:grid-cols-4">
          <Card className="p-4">
            <div className="text-xs font-medium uppercase text-muted-foreground">Total users</div>
            <div className="mt-1 text-2xl font-bold">{stats.data.total_users}</div>
          </Card>
          <Card className="p-4">
            <div className="text-xs font-medium uppercase text-muted-foreground">Total disk usage</div>
            <div className="mt-1 text-2xl font-bold">{fmtBytes(stats.data.total_size_bytes)}</div>
          </Card>
          <Card className="p-4">
            <div className="text-xs font-medium uppercase text-muted-foreground">Total transactions</div>
            <div className="mt-1 text-2xl font-bold">{stats.data.total_transactions}</div>
          </Card>
          <Card className="p-4">
            <div className="text-xs font-medium uppercase text-muted-foreground">Password-protected</div>
            <div className="mt-1 text-2xl font-bold">{stats.data.users_with_password}/{stats.data.total_users}</div>
          </Card>
        </div>
      )}


      <div className="mb-6 grid grid-cols-1 items-start gap-5 xl:grid-cols-2">
      {(tenantsByAccount.size > 0 || standaloneTenants.length > 0) && (
        <Card className="p-4">
          <div className="mb-3 flex items-center justify-between">
            <h2 className="text-sm font-semibold">Accounts &amp; profiles</h2>
            <ToggleGroup
              type="single" variant="outline" size="sm" value={treeViewMode}
              onValueChange={(v) => v && setTreeViewMode(v as 'tree' | 'list')}
            >
              <ToggleGroupItem value="tree" aria-label="Tree view"><FolderTree className="size-3.5" /></ToggleGroupItem>
              <ToggleGroupItem value="list" aria-label="List view"><List className="size-3.5" /></ToggleGroupItem>
            </ToggleGroup>
          </div>

          {treeViewMode === 'tree' ? (
            <div className="flex flex-col gap-4">
              {[...tenantsByAccount.entries()].map(([account, tenants]) => {
                const totalBytes = tenants.reduce((sum, t) => sum + t.db_size_bytes, 0);
                return (
                  <div key={account}>
                    <div className="flex items-center justify-between text-sm font-medium">
                      {renamingAccount === account ? (
                        <div className="flex items-center gap-1">
                          <Folder className="size-3.5 shrink-0 text-muted-foreground" />
                          <Input
                            autoFocus value={renameValue} className="h-6 w-28 text-xs" disabled={renameAccount.isPending}
                            onChange={(e) => setRenameValue(e.target.value)}
                            onKeyDown={(e) => {
                              if (e.key === 'Enter') submitRenameAccount(account);
                              if (e.key === 'Escape') setRenamingAccount(null);
                            }}
                          />
                          <Button
                            variant="ghost" size="icon" className="size-6 text-muted-foreground hover:text-foreground"
                            disabled={renameAccount.isPending} onClick={() => submitRenameAccount(account)} aria-label="Save new name"
                          >
                            {renameAccount.isPending ? <Loader2 className="size-3 animate-spin" /> : <Check className="size-3" />}
                          </Button>
                          <Button
                            variant="ghost" size="icon" className="size-6 text-muted-foreground hover:text-destructive"
                            disabled={renameAccount.isPending} onClick={() => setRenamingAccount(null)} aria-label="Cancel rename"
                          >
                            <X className="size-3" />
                          </Button>
                        </div>
                      ) : (
                        <span className="flex items-center gap-1.5">
                          <Folder className="size-3.5 text-muted-foreground" />{account}
                          <WayBadge way={googleWay.get(account)} />
                          {googleWay.get(account) === 'signin' && phoneKey.has(account) && (
                            <Badge variant="outline" className="h-4 px-1.5 text-[10px] font-normal" title="The phone reads its Sheets with a view-only key">Phone key</Badge>
                          )}
                          {!readOnly && <>
                          <button
                            type="button" className="text-muted-foreground/50 hover:text-foreground"
                            onClick={() => startRenameAccount(account)} aria-label={`Rename account ${account}`}
                          >
                            <Pencil className="size-3" />
                          </button>
                          <button
                            type="button" className="text-muted-foreground/50 hover:text-destructive disabled:opacity-40"
                            disabled={tenants.some((t) => t.is_active) || deleteAccount.isPending}
                            title={tenants.some((t) => t.is_active) ? "Can't delete an account with the active profile" : 'Delete account'}
                            onClick={() => handleDeleteAccount(account, tenants.length)} aria-label={`Delete account ${account}`}
                          >
                            <Trash2 className="size-3" />
                          </button>
                          </>}
                        </span>
                      )}
                      <span className="text-xs font-normal text-muted-foreground">{fmtBytes(totalBytes)}</span>
                    </div>
                    {renameAccount.isError && renamingAccount === null && (
                      <p className="ml-5 mt-0.5 text-xs text-destructive">{(renameAccount.error as Error).message}</p>
                    )}
                    <div className="ml-2 mt-1.5 flex flex-col gap-1 border-l pl-3">
                      {tenants.length === 0 ? (
                        <span className="text-xs italic text-muted-foreground">No profiles yet</span>
                      ) : (
                        tenants.map((t) => (
                          <div key={t.username} className="flex items-center justify-between text-xs text-muted-foreground">
                            <span className="flex items-center gap-1.5"><User className="size-3 shrink-0" />{t.username}{t.is_active ? ' · active' : ''}</span>
                            <span>{fmtBytes(t.db_size_bytes)}</span>
                          </div>
                        ))
                      )}
                    </div>
                  </div>
                );
              })}
              {standaloneTenants.length > 0 && (
                <div className="flex flex-col gap-1">
                  {standaloneTenants.map((t) => (
                    <div key={t.username} className="flex items-center justify-between text-sm font-medium">
                      <span className="flex items-center gap-1.5">
                        <User className="size-3.5 shrink-0 text-muted-foreground" />{t.username}{t.is_active ? ' · active' : ''}
                        {t.is_admin && <Badge variant="outline" className="h-4 px-1.5 text-[10px] font-normal" title="Kept on this computer only: never synced to a Sheet">Local</Badge>}
                      </span>
                      <span className="text-xs font-normal text-muted-foreground">{fmtBytes(t.db_size_bytes)}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          ) : (
            <div className="flex flex-col gap-1">
              {[...tenantsByAccount.entries()].flatMap(([account, tenants]) => tenants.map((t) => ({ ...t, accountLabel: account })))
                .concat(standaloneTenants.map((t) => ({ ...t, accountLabel: 'No account' })))
                .sort((a, b) => a.accountLabel.localeCompare(b.accountLabel) || a.username.localeCompare(b.username))
                .map((t) => (
                  <div key={t.username} className="flex items-center justify-between rounded px-1.5 py-1 text-xs hover:bg-accent/50">
                    <span className="flex items-center gap-1.5 text-muted-foreground">
                      <User className="size-3 shrink-0" />
                      <span className="font-medium text-foreground">{t.username}</span>
                      {t.is_active && ' · active'}
                      <Badge variant="outline" className="h-4 px-1.5 text-[10px] font-normal">{t.accountLabel}</Badge>
                    </span>
                    <span className="text-muted-foreground">{fmtBytes(t.db_size_bytes)}</span>
                  </div>
                ))}
            </div>
          )}
        </Card>
      )}
      {!readOnly && (
          <Card className="p-4">
            <h2 className="mb-1 text-sm font-semibold">Trash</h2>
            <p className="mb-3 text-xs text-muted-foreground">
              A deleted account's profiles and data are untouched - restore it, or permanently delete it here.
            </p>
            {(trashedAccounts.data ?? []).length === 0 ? (
              <p className="text-sm text-muted-foreground">Empty.</p>
            ) : (
              <div className="flex flex-col gap-1.5">
                {trashedAccounts.data!.map((a) => {
                  const profileCount = users.filter((u) => u.account === a.username).length;
                  return (
                    <div key={a.username} className="flex items-center justify-between rounded-md border px-3 py-2">
                      <span className="text-sm font-medium">{a.username}</span>
                      <div className="flex gap-1">
                        <Button
                          variant="outline" size="sm" className="h-7 text-xs"
                          disabled={restoreAccount.isPending}
                          onClick={() => handleRestoreAccount(a.username)}
                        >
                          Restore
                        </Button>
                        <Button
                          variant="outline" size="sm" className="h-7 text-xs text-destructive hover:text-destructive"
                          disabled={permanentlyDeleteAccount.isPending}
                          onClick={() => handlePermanentlyDeleteAccount(a.username, profileCount)}
                        >
                          Delete forever
                        </Button>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </Card>
      )}
      </div>
      {!readOnly && (
          <Card className="p-4">
            <h2 className="mb-1 text-sm font-semibold">Create a new account</h2>
            <p className="mb-3 text-xs text-muted-foreground">
              Its owner adds their own profiles once logged in, from Settings - not here.
            </p>
            <div className="flex flex-col gap-2.5">
              <Input
                placeholder="Account username" value={newAccountUsername}
                onChange={(e) => setNewAccountUsername(e.target.value)}
              />
              {has('google_signin') && (
                <fieldset className="flex flex-col gap-1.5 text-sm">
                  <legend className="mb-1 text-xs text-muted-foreground">How its profiles reach Google Sheets (chosen once) <GoogleWaysInfo /></legend>
                  <label className="flex items-center gap-2">
                    <input type="radio" name="new-account-google" checked={newAccountGoogle === 'key'} onChange={() => setNewAccountGoogle('key')} />
                    <span>Service account key: set on its Account settings <WayTag way="key" /></span>
                  </label>
                  <label className={cn('flex items-center gap-2', !googleClient.data?.configured && 'cursor-not-allowed opacity-60')}>
                    <input type="radio" name="new-account-google" disabled={!googleClient.data?.configured}
                      checked={newAccountGoogle === 'signin'} onChange={() => setNewAccountGoogle('signin')} />
                    <span>Sign in with Google: its owner signs in, Sheets made for them <WayTag way="signin" /></span>
                  </label>
                  {googleClient.data && !googleClient.data.configured && (
                    <p className="pl-6 text-xs text-muted-foreground">Needs the Google sign-in client: upload it under Google sign-in first.</p>
                  )}
                </fieldset>
              )}
              <Button
                disabled={!newAccountUsername.trim() || createAccount.isPending}
                onClick={handleCreateAccount}
              >
                Create account
              </Button>
              {createAccount.isError && <p className="text-xs text-destructive">{(createAccount.error as Error).message}</p>}
            </div>
          </Card>
      )}


      </>}
      {tab === 'google' && <GoogleClientCard />}
      {tab === 'backups' && <BackupCard />}
      {tab === 'wifi' && <WifiSharingCard />}
      {tab === 'ai' && <AiModelsCard />}
      {tab === 'speed' && <SpeedCard />}
      {tab === 'security' && <div className="max-w-2xl space-y-4">
          <Card className="max-w-md p-4">
            <h2 className="mb-1 text-sm font-semibold">Admin password</h2>
            <p className="mb-3 text-xs text-muted-foreground">
              {admin?.has_password
                ? 'Change the password that gates creating/deleting users.'
                : "Not set yet - anyone can create or delete users. Set one to lock this down."}
            </p>
            <div className="flex flex-col gap-2.5">
              {admin?.has_password && (
                <div className="flex flex-col gap-1.5">
                  <Label htmlFor="admin-current-pw">Current password</Label>
                  <Input
                    id="admin-current-pw" type="password"
                    value={currentAdminPw} onChange={(e) => setCurrentAdminPw(e.target.value)}
                  />
                </div>
              )}
              <div className="flex flex-col gap-1.5">
                <Label htmlFor="admin-next-pw">New password</Label>
                <Input
                  id="admin-next-pw" type="password"
                  value={nextAdminPw} onChange={(e) => setNextAdminPw(e.target.value)}
                />
              </div>
              <Button
                disabled={!admin || nextAdminPw.length < 4 || changeAdminPw.isPending}
                onClick={() => changeAdminPw.mutate()}
              >
                {admin?.has_password ? 'Change password' : 'Set password'}
              </Button>
              {changeAdminPw.isSuccess && <p className="text-xs text-green-600">Saved.</p>}
              {changeAdminPw.isError && <p className="text-xs text-destructive">{(changeAdminPw.error as Error).message}</p>}
            </div>
          </Card>
          <TwoStepCard who="admin" hasPassword={!!admin?.has_password} />
      </div>}
        </div>
      </div>

      {dialog}
    </>
  );
}
