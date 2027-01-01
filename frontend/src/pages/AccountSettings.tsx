import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { Smartphone } from 'lucide-react';
import { api } from '../lib/api';
import { colorsFor } from '../lib/profileColors';
import { useIsDark } from '@/lib/useIsDark';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { TwoStepCard } from '@/components/TwoStep';
import { Label } from '@/components/ui/label';
import { KeyRow } from '@/components/KeyRow';
import { ProfilesHealth } from '@/components/ProfilesHealth';
import { ScopeNote } from '@/components/ScopeNote';
import { PhoneLinkCard } from '@/components/PhoneLink';
import { InboxSheetCard } from '@/components/InboxSheetCard';
import { GoogleSignInCard } from '@/components/GoogleSignIn';
import { GoogleSwitchCard } from '@/components/GoogleSwitch';
import { SignedInDevices } from '@/components/SignedInDevices';
import { usePhoneInbox } from '../lib/usePhoneInbox';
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
  const { has, readOnly, thisComputer } = useCapabilities();
  const phone = usePhoneInbox();
  const tagsOf = (name: string) => users.data?.find((u) => u.username === name)?.tags ?? [];
  const tenantNames = (accountMe.data?.tenants ?? []).map((t) => t.username);
  const profileNames = tenantNames.length > 3 ? `all ${tenantNames.length} profiles` : tenantNames.join(', ');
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

  if (users.isPending) return null;
  if (!account) {
    return (
      <div className="space-y-6">
        <h1 className="text-2xl font-bold tracking-tight">Account settings</h1>
        <p className="text-sm text-muted-foreground">
          This profile isn't in an account.
        </p>
      </div>
    );
  }

  // A long page: on a wide screen a menu beside it goes straight to each part.
  const parts = [
    ['password', 'Password'], ['two-step', 'Two-step login'], ...(has('devices') ? [['devices', 'Signed-in devices']] : []),
    ['profiles', 'Profiles'], ['google', 'Google'], ...(has('phone_inbox') && phone.data ? [['phone', 'Phone']] : []),
  ];
  return (
    <div className="xl:grid xl:grid-cols-[minmax(0,1fr)_11rem] xl:gap-8">
    <div className="min-w-0 space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">Account settings</h1>
        <ScopeNote kind="account" name={account} />
        <p className="mt-1 text-sm text-muted-foreground">
          What only the open profile has is in <Link className="underline" to="/settings">Settings</Link>.
        </p>
      </div>

      <Card id="password" className="scroll-mt-6">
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
      <div id="two-step" className="scroll-mt-6">{account && <TwoStepCard who={{ account }} hasPassword={!!accountMe.data?.has_password} />}</div>

      {has('devices') && <div id="devices" className="scroll-mt-6"><SignedInDevices /></div>}

      <div id="profiles" className="scroll-mt-6"><ProfilesHealth
        account={account} tenants={accountMe.data?.tenants ?? []} colorOf={profileColor} tagsOf={tagsOf}
        phone={has('phone_inbox') ? phone.data : undefined}
        keyEmails={{ writer: config.data?.account_keys?.writer ?? null, reader: config.data?.account_keys?.reader ?? null }}
      /></div>

      <div id="google" className="scroll-mt-6 space-y-6">
      {accountMe.data?.google === 'signin' && has('google_signin') ? (
      <>
      <GoogleSignInCard account={account} />
      <Card>
        <CardHeader>
          <CardTitle>Phone's view-only key</CardTitle>
          <CardDescription>
            The phone doesn't sign in: it reads {account}'s Sheets with this key. Each Sheet made by the sign-in is
            shared with it, read-only, by itself. Set on this computer only.
          </CardDescription>
        </CardHeader>
        <KeyRow
          label="Reader" email={config.data?.account_keys?.reader ?? null}
          used={config.data?.account_keys?.reader ? profileNames : undefined}
          upload={async (json) => { const r = await api.uploadAccountCredentials('reader', json); queryClient.invalidateQueries({ queryKey: ['googleMe'] }); return r; }}
          clear={() => api.clearAccountCredentials('reader')}
          help="Viewer access to the Sheets the sign-in made: the linked phone gets it to read them."
        />
      </Card>
      </>
      ) : (
      <Card id="google-keys">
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
      )}
      {has('google_signin') && !readOnly && thisComputer && <GoogleSwitchCard />}
      </div>

      {has('phone_inbox') && phone.data && (
        <section id="phone" className="scroll-mt-6 space-y-2">
          <h2 className="flex items-center gap-2 text-base font-semibold"><Smartphone className="size-4" />Phone</h2>
          <p className="text-sm text-muted-foreground">
            The phone linked to this computer, and whether {account}'s profiles are on it. What it sends waits in
            the <Link className="underline" to="/phone">Phone queue</Link>.
          </p>
          <PhoneLinkCard data={phone.data} />
          <InboxSheetCard account={account} />
        </section>
      )}
    </div>
      <nav aria-label="On this page" className="hidden xl:block">
        <div className="sticky top-20 flex flex-col gap-0.5 border-l pl-3 text-sm">
          <span className="mb-1 text-xs font-medium text-muted-foreground">On this page</span>
          {parts.map(([id, label]) => (
            <a key={id} href={`#${id}`} className="rounded px-2 py-1 text-muted-foreground transition-colors hover:bg-accent/60 hover:text-foreground">{label}</a>
          ))}
        </div>
      </nav>
    </div>
  );
}
