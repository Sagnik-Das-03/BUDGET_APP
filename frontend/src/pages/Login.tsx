import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { ChevronRight, ShieldCheck, User as UserIcon } from 'lucide-react';
import { api } from '../lib/api';
import { useCapabilities } from '../lib/useCapabilities';
import { markLoginGatePassed } from '../lib/loginGate';
import { Version } from '@/components/Version'
import { Welcome } from '@/components/Welcome';
import { UpdateNotice } from '@/components/UpdateNotice';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { CodeField, ForgotPassword } from '@/components/TwoStep';
import { codeNeeded } from '@/lib/twoStep';

// A temporary password set in bulk for every account during setup (see
// backend's one-off CLI use of UserRegistry.set_account_password) - logging
// in with exactly this value is treated as "you haven't picked your own
// yet" and prompted to set a real one before continuing, rather than
// silently letting a shared default stand in for a real login indefinitely.
const DEFAULT_PASSWORD = 'password';

function AccountSection() {
  const { readOnly, thisComputer } = useCapabilities();
  const loginAccounts = useQuery({ queryKey: ['loginAccounts'], queryFn: () => api.listLoginAccounts() });

  const [account, setAccount] = useState<string | null>(null);
  const [query, setQuery] = useState(''); // past 8 accounts the list gets a search box
  const accounts = (loginAccounts.data ?? []).filter((a) => a.username.toLowerCase().includes(query.trim().toLowerCase()));
  const [password, setPassword] = useState('');
  const [tenants, setTenants] = useState<{ username: string; is_active: boolean }[] | null>(null);
  const [mustSetPassword, setMustSetPassword] = useState(false);
  const [newPassword, setNewPassword] = useState('');
  const [noProfiles, setNoProfiles] = useState(false);
  const [firstProfile, setFirstProfile] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [needCode, setNeedCode] = useState(false); // two-step login: the password was right
  const [code, setCode] = useState('');
  const [forgot, setForgot] = useState(false);
  const [note, setNote] = useState('');

  function pickAccount(username: string) {
    setAccount(username);
    setPassword('');
    setNeedCode(false);
    setCode('');
    setForgot(false);
    setNote('');
    setTenants(null);
    setMustSetPassword(false);
    setNoProfiles(false);
    setFirstProfile('');
    setError(null);
  }

  // No profile-picker screen - goes straight in to whichever of the
  // account's own profiles was last active, or the first one otherwise.
  // Switching to a DIFFERENT one of your own profiles is the nav's own
  // switcher's job once you're actually in, not something to pick here.
  async function enterAccount(tenantList: { username: string; is_active: boolean }[]) {
    const target = tenantList.find((t) => t.is_active) ?? tenantList[0];
    if (!target) {
      setNoProfiles(true);
      setBusy(false);
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await api.activateUser(target.username);
      markLoginGatePassed();
      window.location.href = '/';
    } catch (e) {
      setError((e as Error).message || 'Could not switch');
      setBusy(false);
    }
  }

  // Every other way to add a profile is inside the app, which needs one.
  async function addFirstProfile() {
    const name = firstProfile.trim();
    if (!account || !name) return;
    setBusy(true);
    setError(null);
    try {
      await api.createTenant(account, name);
      await enterAccount([{ username: name, is_active: false }]);
    } catch (e) {
      setError((e as Error).message || 'Could not add the profile');
      setBusy(false);
    }
  }

  async function logIn() {
    if (!account) return;
    setBusy(true);
    setError(null);
    try {
      const result = await api.accountLogin(account, password, needCode ? code : undefined);
      if (password === DEFAULT_PASSWORD && !readOnly) {
        setTenants(result.tenants);
        setMustSetPassword(true);
        setBusy(false);
      } else {
        await enterAccount(result.tenants);
      }
    } catch (e) {
      if (codeNeeded(e)) setNeedCode(true);
      else setError((e as Error).message || 'Could not log in');
      setBusy(false);
    }
  }

  async function finishSetPassword() {
    if (!account || !tenants) return;
    setBusy(true);
    setError(null);
    try {
      await api.accountSetPassword(account, newPassword, DEFAULT_PASSWORD);
      setMustSetPassword(false);
      await enterAccount(tenants);
    } catch (e) {
      setError((e as Error).message || 'Could not set password');
      setBusy(false);
    }
  }

  function skipSetPassword() {
    setMustSetPassword(false);
    if (tenants) enterAccount(tenants);
  }

  if (!account) {
    return (
      <div className="flex flex-col gap-1.5">
        <h1 className="text-base font-semibold">Welcome back</h1>
        <p className="mb-2 text-sm text-muted-foreground">Choose your account to continue.</p>
        {(loginAccounts.data?.length ?? 0) > 8 && (
          <Input autoFocus placeholder="Find your account" aria-label="Find your account" value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => { if (e.key === 'Enter' && accounts.length === 1) pickAccount(accounts[0].username); }} />
        )}
        {accounts.map((a) => (
          <button
            key={a.username} type="button" aria-label={a.username}
            className="group flex items-center gap-3 rounded-lg border px-3 py-2.5 text-left text-sm font-medium transition-colors hover:bg-accent/50"
            onClick={() => pickAccount(a.username)}
          >
            <span aria-hidden className="flex size-8 shrink-0 items-center justify-center rounded-full bg-primary/10 text-sm font-semibold text-primary uppercase">
              {a.username.slice(0, 1)}
            </span>
            <span className="min-w-0 flex-1 truncate">{a.username}</span>
            <ChevronRight aria-hidden className="size-4 text-muted-foreground transition-transform group-hover:translate-x-0.5" />
          </button>
        ))}
        {loginAccounts.isSuccess && loginAccounts.data.length === 0 && (
          <p className="text-sm text-muted-foreground">No accounts yet - ask an admin to create one.</p>
        )}
      </div>
    );
  }

  if (mustSetPassword) {
    return (
      <div className="flex flex-col gap-2.5">
        <p className="text-sm">
          You logged in with the shared default password - set a real one for <strong>{account}</strong> before continuing.
        </p>
        <Input
          type="password" autoFocus placeholder="New password" value={newPassword}
          onChange={(e) => setNewPassword(e.target.value)}
          onKeyDown={(e) => { if (e.key === 'Enter' && newPassword.length >= 4) finishSetPassword(); }}
        />
        <Button disabled={newPassword.length < 4 || busy} onClick={finishSetPassword}>Set password</Button>
        <button type="button" className="text-xs text-muted-foreground underline" onClick={skipSetPassword}>
          Skip for now
        </button>
        {error && <p className="text-xs text-destructive">{error}</p>}
      </div>
    );
  }

  if (noProfiles) {
    return (
      <div className="flex flex-col gap-2.5">
        {readOnly ? (
          <p className="text-sm text-muted-foreground">
            <strong>{account}</strong> has no profiles yet. Add one in the desktop app.
          </p>
        ) : (
          <>
            <p className="text-sm">
              Name the first profile for <strong>{account}</strong>, like a bank or a purpose. You can add more later in Settings.
            </p>
            <Input
              autoFocus placeholder="Profile name" value={firstProfile}
              onChange={(e) => setFirstProfile(e.target.value)}
              onKeyDown={(e) => { if (e.key === 'Enter' && !busy) addFirstProfile(); }}
            />
            <Button disabled={!firstProfile.trim() || busy} onClick={addFirstProfile}>Create profile</Button>
          </>
        )}
        {error && <p className="text-xs text-destructive">{error}</p>}
        <button type="button" className="mt-1 text-left text-xs text-muted-foreground underline" onClick={() => pickAccount('')}>
          Back
        </button>
      </div>
    );
  }

  if (forgot) {
    return (
      <ForgotPassword
        who={{ account }} onBack={() => setForgot(false)}
        onDone={() => { pickAccount(account); setNote('Password changed. Log in with the new one.'); }}
      />
    );
  }

  return (
    <div className="flex flex-col gap-2.5">
      <h1 className="text-base font-semibold">Log in to {account}</h1>
      {note && <p className="text-xs text-emerald-700 dark:text-emerald-400" role="status">{note}</p>}
      <Input
        type="password" autoFocus={!needCode} placeholder="Password (empty if you never set one)" value={password}
        aria-label="Password" disabled={needCode}
        onChange={(e) => setPassword(e.target.value)}
        onKeyDown={(e) => { if (e.key === 'Enter') logIn(); }}
      />
      {needCode && <CodeField id="login-code" value={code} onChange={setCode} onEnter={logIn} />}
      <Button disabled={busy || (needCode && !code.trim())} onClick={logIn}>Log in</Button>
      <div className="flex justify-between">
        <button type="button" className="text-xs text-muted-foreground underline" onClick={() => setAccount(null)}>Back</button>
        {thisComputer && !readOnly && (
          <button type="button" className="text-xs text-muted-foreground underline" onClick={() => { setForgot(true); setError(null); }}>
            Forgot password?
          </button>
        )}
      </div>
      {error && <p className="text-xs text-destructive">{error}</p>}
    </div>
  );
}

function AdminSection() {
  const { readOnly, thisComputer } = useCapabilities();
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [needCode, setNeedCode] = useState(false);
  const [code, setCode] = useState('');
  const [forgot, setForgot] = useState(false);
  const [note, setNote] = useState('');

  async function logIn() {
    setBusy(true);
    setError(null);
    try {
      await api.activateUser('admin', password || undefined, needCode ? code : undefined);
      markLoginGatePassed();
      window.location.href = '/';
    } catch (e) {
      if (codeNeeded(e)) setNeedCode(true);
      else setError((e as Error).message || 'Could not log in');
      setBusy(false);
    }
  }

  if (forgot) {
    return (
      <ForgotPassword
        who="admin" onBack={() => setForgot(false)}
        onDone={() => { setForgot(false); setPassword(''); setNeedCode(false); setCode(''); setNote('Password changed. Log in with the new one.'); }}
      />
    );
  }

  return (
    <div className="flex flex-col gap-2.5">
      {note && <p className="text-xs text-emerald-700 dark:text-emerald-400" role="status">{note}</p>}
      <Input
        type="password" placeholder="Admin password (if one is set)" value={password} aria-label="Admin password" disabled={needCode}
        onChange={(e) => setPassword(e.target.value)}
        onKeyDown={(e) => { if (e.key === 'Enter') logIn(); }}
      />
      {needCode && <CodeField id="admin-login-code" value={code} onChange={setCode} onEnter={logIn} />}
      <Button disabled={busy || (needCode && !code.trim())} onClick={logIn}>Continue as admin</Button>
      {thisComputer && !readOnly && (
        <button type="button" className="self-end text-xs text-muted-foreground underline" onClick={() => { setForgot(true); setError(null); }}>
          Forgot password?
        </button>
      )}
      {error && <p className="text-xs text-destructive">{error}</p>}
    </div>
  );
}

export function Login() {
  const { has, readOnly, thisComputer } = useCapabilities();
  const loginAccounts = useQuery({ queryKey: ['loginAccounts'], queryFn: () => api.listLoginAccounts() });
  // Nobody has an account yet: this is a new install, not a login.
  const firstStart = has('admin') && !readOnly && loginAccounts.data?.length === 0;
  const [section, setSection] = useState<'user' | 'admin'>('user');

  return (
    <div className="flex min-h-screen items-center justify-center bg-background p-6">
      <Card className="w-full max-w-sm gap-0 p-7 shadow-lg">
        <div className="mb-5 flex items-center gap-2 text-lg font-semibold">
          <img src={`${import.meta.env.BASE_URL}favicon.svg?v=2`} alt="" className="size-6 rounded-md" />
          Budget Tracker
          <Version />
        </div>

        {has('admin') && !firstStart && <div className="mb-4 flex gap-1 rounded-md bg-muted p-1">
          <button
            type="button"
            className={`flex flex-1 items-center justify-center gap-1.5 rounded px-2 py-1.5 text-sm ${section === 'user' ? 'bg-background font-medium shadow-sm' : 'text-muted-foreground'}`}
            onClick={() => setSection('user')}
          >
            <UserIcon className="size-3.5" />User
          </button>
          <button
            type="button"
            className={`flex flex-1 items-center justify-center gap-1.5 rounded px-2 py-1.5 text-sm ${section === 'admin' ? 'bg-background font-medium shadow-sm' : 'text-muted-foreground'}`}
            onClick={() => setSection('admin')}
          >
            <ShieldCheck className="size-3.5" />Admin
          </button>
        </div>}

        {section === 'admin' ? <AdminSection /> : firstStart ? <Welcome /> : <AccountSection />}
        {thisComputer && !readOnly && <div className="mt-5"><UpdateNotice /></div>}
      </Card>
    </div>
  );
}
