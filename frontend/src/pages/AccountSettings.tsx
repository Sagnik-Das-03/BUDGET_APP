import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { Check, Loader2, Pencil, Plus, Smartphone, X } from 'lucide-react';
import { api } from '../lib/api';
import { colorsFor } from '../lib/profileColors';
import { useIsDark } from '@/lib/useIsDark';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Badge } from '@/components/ui/badge';
import { KeyRow } from '@/components/KeyRow';
import { ProfileColorPicker } from '@/components/ProfileColorPicker';
import { TagsEditor } from '@/components/TagsEditor';
import { ScopeNote } from '@/components/ScopeNote';
import { useCapabilities } from '../lib/useCapabilities';

/** What belongs to the logged-in account rather than one profile: its
 *  password, its profiles and the Google keys they all use. Settings holds
 *  the open profile's own. */
export function AccountSettings() {
  const queryClient = useQueryClient();
  const invalidate = (key: string) => queryClient.invalidateQueries({ queryKey: [key] });
  const users = useQuery({ queryKey: ['users'], queryFn: () => api.listUsers() });
  const config = useQuery({ queryKey: ['syncConfig'], queryFn: api.syncConfig });
  const activeUser = users.data?.find((u) => u.is_active);
  const account = activeUser?.account ?? null;
  const accountMe = useQuery({ queryKey: ['accountMe'], queryFn: () => api.accountMe(), retry: false, enabled: !!account });
  const isDark = useIsDark();
  const { has } = useCapabilities();
  const phone = useQuery({ queryKey: ['phoneInbox'], queryFn: api.phoneInbox, enabled: !!account && has('phone_inbox') });
  const tagsOf = (name: string) => users.data?.find((u) => u.username === name)?.tags ?? [];
  const profileNames = (accountMe.data?.tenants ?? []).map((t) => t.username).join(', ');
  // In All profiles' order (by name), so an automatic colour here is the one shown there.
  const profileColor = colorsFor(
    [...(accountMe.data?.tenants ?? [])].sort((a, b) => a.username.localeCompare(b.username, undefined, { sensitivity: 'base' }))
      .map((t) => ({ name: t.username, color: t.color, color_slot: t.color_slot })), isDark);

  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const setPassword = useMutation({
    mutationFn: () => api.accountSetPassword(account!, newPassword, currentPassword || undefined),
    onSuccess: () => { invalidate('accountMe'); setCurrentPassword(''); setNewPassword(''); },
  });

  // Adding and renaming a profile of your own account: no admin password,
  // the account login this browser carries is the check.
  const [newProfile, setNewProfile] = useState('');
  const addProfile = useMutation({
    mutationFn: () => api.createTenant(account!, newProfile.trim()),
    onSuccess: () => { invalidate('users'); invalidate('userStats'); invalidate('accountMe'); setNewProfile(''); },
  });
  const [renaming, setRenaming] = useState<string | null>(null);
  const [renameValue, setRenameValue] = useState('');
  const rename = useMutation({
    mutationFn: ({ username, newUsername }: { username: string; newUsername: string }) => api.renameUser(username, newUsername),
    onSuccess: () => { invalidate('users'); invalidate('userStats'); invalidate('accountMe'); setRenaming(null); },
  });
  function submitRename(username: string) {
    const next = renameValue.trim();
    if (!next || next === username) return setRenaming(null);
    rename.mutate({ username, newUsername: next });
  }

  if (users.isPending) return null;
  if (!account) {
    return (
      <div className="space-y-6">
        <h1 className="text-2xl font-semibold tracking-tight">Account</h1>
        <p className="text-sm text-muted-foreground">
          This profile isn't in an account. Its password and keys are in <Link className="underline" to="/settings">Settings</Link>.
        </p>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Account — {account}</h1>
        <ScopeNote kind="account" name={account} />
        <p className="mt-1 text-sm text-muted-foreground">
          What only the open profile has is in <Link className="underline" to="/settings">Settings</Link>.
        </p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Password</CardTitle>
          <CardDescription>
            {accountMe.data?.has_password
              ? `The login for ${account}, for every profile in it.`
              : `${account} has no password yet: anyone with this computer can open all its profiles. Set one to require it.`}
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-wrap items-end gap-2.5">
          {accountMe.data?.has_password && (
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="current-account-password">Current password</Label>
              <Input id="current-account-password" type="password" className="w-48"
                value={currentPassword} onChange={(e) => setCurrentPassword(e.target.value)} />
            </div>
          )}
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="new-account-login-password">New password</Label>
            <Input id="new-account-login-password" type="password" className="w-48"
              value={newPassword} onChange={(e) => setNewPassword(e.target.value)} />
          </div>
          <Button disabled={newPassword.length < 4 || setPassword.isPending} onClick={() => setPassword.mutate()}>
            {accountMe.data?.has_password ? 'Change password' : 'Set password'}
          </Button>
          {setPassword.isSuccess && <span className="text-sm text-green-600">Saved.</span>}
          {setPassword.isError && <span className="text-sm text-destructive">{(setPassword.error as Error).message}</span>}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Profiles</CardTitle>
          <CardDescription>Each with its colour on All profiles and in the charts, and its tags (click to edit).</CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-4">
          <div className="flex flex-col gap-1.5">
            {(accountMe.data?.tenants ?? []).map((t) => (
              <div key={t.username} className="flex items-center justify-between rounded-md border px-3 py-2">
                {renaming === t.username ? (
                  <div className="flex items-center gap-1">
                    <Input autoFocus value={renameValue} className="h-7 w-40" disabled={rename.isPending}
                      onChange={(e) => setRenameValue(e.target.value)}
                      onKeyDown={(e) => { if (e.key === 'Enter') submitRename(t.username); if (e.key === 'Escape') setRenaming(null); }} />
                    <Button variant="ghost" size="icon" className="size-7 text-muted-foreground hover:text-foreground"
                      disabled={rename.isPending} onClick={() => submitRename(t.username)} aria-label="Save new name">
                      {rename.isPending ? <Loader2 className="size-3.5 animate-spin" /> : <Check className="size-3.5" />}
                    </Button>
                    <Button variant="ghost" size="icon" className="size-7 text-muted-foreground hover:text-destructive"
                      disabled={rename.isPending} onClick={() => setRenaming(null)} aria-label="Cancel rename">
                      <X className="size-3.5" />
                    </Button>
                  </div>
                ) : (
                  <span className="flex flex-wrap items-center gap-2 text-sm font-medium">
                    <ProfileColorPicker profile={t.username} picked={t.color} shown={profileColor(t.username)} />
                    {t.username}
                    {t.is_active && <Badge variant="secondary">open</Badge>}
                    <TagsEditor profile={t.username} tags={tagsOf(t.username)} />
                  </span>
                )}
                {renaming !== t.username && (
                  <Button variant="ghost" size="icon" className="size-7 text-muted-foreground hover:text-foreground"
                    onClick={() => { setRenaming(t.username); setRenameValue(t.username); rename.reset(); }} aria-label={`Rename ${t.username}`}>
                    <Pencil className="size-3.5" />
                  </Button>
                )}
              </div>
            ))}
            {rename.isError && <p className="text-xs text-destructive">{(rename.error as Error).message}</p>}
          </div>
          <div className="flex items-end gap-2">
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="new-profile-username">Add a profile</Label>
              <Input id="new-profile-username" className="w-48" placeholder="Name"
                value={newProfile} onChange={(e) => setNewProfile(e.target.value)}
                onKeyDown={(e) => { if (e.key === 'Enter' && newProfile.trim()) addProfile.mutate(); }} />
            </div>
            <Button disabled={!newProfile.trim() || addProfile.isPending} onClick={() => addProfile.mutate()}>
              <Plus className="size-4" />Add
            </Button>
          </div>
          {addProfile.isError && <p className="text-xs text-destructive">{(addProfile.error as Error).message}</p>}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Google keys</CardTitle>
          <CardDescription>
            Set once: every profile in {account} uses them straight away, in place of its own, and so does a profile
            added later. Replacing one changes all of them. Share each profile's Sheet with these keys' emails.
            Set on this computer only.
          </CardDescription>
        </CardHeader>
        <KeyRow
          label="Writer" email={config.data?.account_keys?.writer ?? null}
          used={config.data?.account_keys?.writer ? profileNames : undefined}
          upload={(json) => api.uploadAccountCredentials('writer', json)} clear={() => api.clearAccountCredentials('writer')}
          help="Editor access to every Sheet of this account's profiles: the desktop syncs them with it. Removing it leaves them with no writer key."
        />
        <KeyRow
          label="Reader" email={config.data?.account_keys?.reader ?? null}
          used={config.data?.account_keys?.reader ? profileNames : undefined}
          upload={(json) => api.uploadAccountCredentials('reader', json)} clear={() => api.clearAccountCredentials('reader')}
          help="Viewer access to the same Sheets: the linked phone gets it to read them. Removing it leaves them with no reader key."
        />
      </Card>

      {has('phone_inbox') && phone.data && (
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2"><Smartphone className="size-4" />Phone</CardTitle>
            <CardDescription>
              {!phone.data.phone
                ? 'No phone is linked to this computer.'
                : phone.data.on_phone
                  ? `${account}'s profiles are on ${phone.data.phone}.`
                  : `${account}'s profiles aren't on ${phone.data.phone}.`}
              {phone.data.phone && phone.data.not_on_phone.length > 0 && ` Not there yet: ${phone.data.not_on_phone.join(', ')}.`}
              {' '}<Link className="underline" to="/phone">Open Phone</Link>
            </CardDescription>
          </CardHeader>
        </Card>
      )}
    </div>
  );
}
