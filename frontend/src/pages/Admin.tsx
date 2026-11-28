import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { Check, Folder, FolderTree, KeyRound, List, Loader2, Pencil, Trash2, User, X } from 'lucide-react';
import { api } from '../lib/api';
import { useConfirmDialog } from '../lib/useConfirmDialog';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Card } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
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
export function Admin() {
  const queryClient = useQueryClient();
  const { confirm, dialog } = useConfirmDialog();
  const stats = useQuery({ queryKey: ['userStats'], queryFn: () => api.getUserStats() });
  const loginAccounts = useQuery({ queryKey: ['loginAccounts'], queryFn: () => api.listLoginAccounts() });
  const [treeViewMode, setTreeViewMode] = useState<'tree' | 'list'>('tree');
  const [adminPassword, setAdminPassword] = useState('');

  const [newAccountUsername, setNewAccountUsername] = useState('');

  const [currentAdminPw, setCurrentAdminPw] = useState('');
  const [nextAdminPw, setNextAdminPw] = useState('');

  const [renamingAccount, setRenamingAccount] = useState<string | null>(null);
  const [renameValue, setRenameValue] = useState('');

  function invalidateUserQueries() {
    queryClient.invalidateQueries({ queryKey: ['userStats'] });
    queryClient.invalidateQueries({ queryKey: ['users'] });
    queryClient.invalidateQueries({ queryKey: ['loginAccounts'] });
  }

  // Admin creates/renames ACCOUNTS only - adding or renaming a PROFILE under
  // one is that account's own job, once logged into it (see Settings),
  // not an admin action at all (see app/api/account_login.py).
  const createAccount = useMutation({
    mutationFn: () => api.createAccount(newAccountUsername.trim(), adminPassword || undefined),
    onSuccess: () => {
      invalidateUserQueries();
      setNewAccountUsername('');
    },
  });

  const renameAccount = useMutation({
    mutationFn: ({ username, newUsername }: { username: string; newUsername: string }) =>
      api.renameAccount(username, newUsername, adminPassword || undefined),
    onSuccess: () => {
      invalidateUserQueries();
      setRenamingAccount(null);
    },
  });

  const del = useMutation({
    mutationFn: (username: string) => api.deleteUser(username, adminPassword || undefined),
    onSuccess: invalidateUserQueries,
  });

  const clearPassword = useMutation({
    mutationFn: (username: string) => api.clearUserPassword(username, adminPassword || undefined),
    onSuccess: invalidateUserQueries,
  });

  const admin = stats.data?.users.find((u) => u.username.toLowerCase() === 'admin');
  const changeAdminPw = useMutation({
    mutationFn: () => api.setUserPassword(admin!.username, nextAdminPw, currentAdminPw || undefined),
    onSuccess: () => {
      invalidateUserQueries();
      // The freshly-set password immediately becomes correct for the
      // "authorize" field below too, so changing/setting it here doesn't
      // force retyping it a second time to create or delete a user next.
      setAdminPassword(nextAdminPw);
      setCurrentAdminPw('');
      setNextAdminPw('');
    },
  });

  async function handleDelete(username: string) {
    const ok = await confirm(
      `Permanently delete "${username}" and all of its data? This can't be undone.`,
      { title: 'Delete user', confirmLabel: 'Delete' },
    );
    if (ok) del.mutate(username);
  }

  async function handleClearPassword(username: string) {
    const ok = await confirm(
      `Remove the password for "${username}"? Anyone will be able to switch into that profile without one until a new password is set.`,
      { title: 'Reset password', confirmLabel: 'Remove password' },
    );
    if (ok) clearPassword.mutate(username);
  }

  function startRenameAccount(username: string) {
    setRenamingAccount(username);
    setRenameValue(username);
    renameAccount.reset();
  }

  function submitRenameAccount(username: string) {
    const newUsername = renameValue.trim();
    if (!newUsername || newUsername === username) {
      setRenamingAccount(null);
      return;
    }
    renameAccount.mutate({ username, newUsername });
  }

  const users = stats.data?.users ?? [];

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
        Manage user profiles - each one is a fully separate database, with its own (optional)
        Google Sheet.
      </p>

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

      {(tenantsByAccount.size > 0 || standaloneTenants.length > 0) && (
        <Card className="mb-6 p-4">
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
                          <button
                            type="button" className="text-muted-foreground/50 hover:text-foreground"
                            onClick={() => startRenameAccount(account)} aria-label={`Rename account ${account}`}
                          >
                            <Pencil className="size-3" />
                          </button>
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
                      <span className="flex items-center gap-1.5"><User className="size-3.5 shrink-0 text-muted-foreground" />{t.username}{t.is_active ? ' · active' : ''}</span>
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

      <div className="grid grid-cols-1 items-start gap-5 lg:grid-cols-[1fr_320px]">
        <div>
          <Card className="p-0">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>User</TableHead>
                  <TableHead>Transactions</TableHead>
                  <TableHead>Disk usage</TableHead>
                  <TableHead>Password</TableHead>
                  <TableHead className="text-right">Actions</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {users.map((u) => (
                  <TableRow key={u.username}>
                    <TableCell className="font-medium">
                      <div className="flex items-center gap-1.5">
                        {u.username}
                        {u.is_active && <Badge variant="secondary">active</Badge>}
                      </div>
                      {u.tags.length > 0 && (
                        <div className="mt-1 flex flex-wrap gap-1">
                          {u.tags.map((t) => (
                            <Badge key={t} variant="outline" className="text-[10px] font-normal text-muted-foreground">{t}</Badge>
                          ))}
                        </div>
                      )}
                    </TableCell>
                    <TableCell>{u.transaction_count}</TableCell>
                    <TableCell>{fmtBytes(u.db_size_bytes)}</TableCell>
                    <TableCell className="text-muted-foreground">{u.has_password ? 'Set' : '—'}</TableCell>
                    <TableCell className="text-right">
                      <div className="flex justify-end gap-1">
                        {u.has_password && (
                          <Button
                            variant="ghost" size="icon" className="text-muted-foreground hover:text-foreground"
                            disabled={clearPassword.isPending}
                            title={`Reset ${u.username}'s password`}
                            onClick={() => handleClearPassword(u.username)}
                            aria-label={`Reset ${u.username}'s password`}
                          >
                            <KeyRound className="size-4" />
                          </Button>
                        )}
                        <Button
                          variant="ghost" size="icon" className="text-muted-foreground hover:text-destructive"
                          disabled={u.is_active || users.length <= 1 || del.isPending}
                          title={u.is_active ? "Can't delete the currently active user" : 'Delete user'}
                          onClick={() => handleDelete(u.username)}
                          aria-label={`Delete ${u.username}`}
                        >
                          <Trash2 className="size-4" />
                        </Button>
                      </div>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </Card>
          {del.isError && <p className="mt-3 text-sm text-destructive">{(del.error as Error).message}</p>}
          {clearPassword.isError && (
            <p className="mt-3 text-sm text-destructive">{(clearPassword.error as Error).message}</p>
          )}
        </div>

        <div className="flex flex-col gap-5">
          <Card className="p-4">
            <Label htmlFor="admin-authorize-pw" className="text-sm font-semibold">Authorize</Label>
            <p className="mb-3 mt-1 text-xs text-muted-foreground">
              Required to create or delete a user below, if a password is set (see "Admin password").
            </p>
            <Input
              id="admin-authorize-pw"
              type="password"
              placeholder="Admin password"
              value={adminPassword}
              onChange={(e) => setAdminPassword(e.target.value)}
            />
          </Card>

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
              <Button
                disabled={!newAccountUsername.trim() || createAccount.isPending}
                onClick={() => createAccount.mutate()}
              >
                Create account
              </Button>
              {createAccount.isError && <p className="text-xs text-destructive">{(createAccount.error as Error).message}</p>}
            </div>
          </Card>

          <Card className="p-4">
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
        </div>
      </div>

      {dialog}
    </>
  );
}
