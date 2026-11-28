import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Check, ShieldCheck, User as UserIcon, Wallet } from 'lucide-react';
import { api } from '../lib/api';
import { markLoginGatePassed } from '../lib/loginGate';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { Input } from '@/components/ui/input';

// A temporary password set in bulk for every account during setup (see
// backend's one-off CLI use of UserRegistry.set_account_password) - logging
// in with exactly this value is treated as "you haven't picked your own
// yet" and prompted to set a real one before continuing, rather than
// silently letting a shared default stand in for a real login indefinitely.
const DEFAULT_PASSWORD = 'password';

function AccountSection() {
  const loginAccounts = useQuery({ queryKey: ['loginAccounts'], queryFn: () => api.listLoginAccounts() });

  const [account, setAccount] = useState<string | null>(null);
  const [password, setPassword] = useState('');
  const [tenants, setTenants] = useState<{ username: string; is_active: boolean }[] | null>(null);
  const [mustSetPassword, setMustSetPassword] = useState(false);
  const [newPassword, setNewPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  function pickAccount(username: string) {
    setAccount(username);
    setPassword('');
    setTenants(null);
    setMustSetPassword(false);
    setError(null);
  }

  async function logIn() {
    if (!account) return;
    setBusy(true);
    setError(null);
    try {
      const result = await api.accountLogin(account, password);
      setTenants(result.tenants);
      setMustSetPassword(password === DEFAULT_PASSWORD);
      setBusy(false);
    } catch (e) {
      setError((e as Error).message || 'Could not log in');
      setBusy(false);
    }
  }

  async function finishSetPassword() {
    if (!account) return;
    setBusy(true);
    setError(null);
    try {
      await api.accountSetPassword(account, newPassword, DEFAULT_PASSWORD);
      setMustSetPassword(false);
      setBusy(false);
    } catch (e) {
      setError((e as Error).message || 'Could not set password');
      setBusy(false);
    }
  }

  async function pickTenant(username: string) {
    setBusy(true);
    setError(null);
    try {
      await api.activateUser(username);
      markLoginGatePassed();
      window.location.href = '/';
    } catch (e) {
      setError((e as Error).message || 'Could not switch');
      setBusy(false);
    }
  }

  if (!account) {
    return (
      <div className="flex flex-col gap-1.5">
        {(loginAccounts.data ?? []).map((a) => (
          <button
            key={a.username} type="button"
            className="rounded-md border px-3 py-2 text-left text-sm hover:bg-accent/50"
            onClick={() => pickAccount(a.username)}
          >
            {a.username}
          </button>
        ))}
        {loginAccounts.isSuccess && loginAccounts.data.length === 0 && (
          <p className="text-sm text-muted-foreground">No accounts yet - ask an admin to create one.</p>
        )}
      </div>
    );
  }

  if (tenants && mustSetPassword) {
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
        <button type="button" className="text-xs text-muted-foreground underline" onClick={() => setMustSetPassword(false)}>
          Skip for now
        </button>
        {error && <p className="text-xs text-destructive">{error}</p>}
      </div>
    );
  }

  if (tenants) {
    return (
      <div className="flex flex-col gap-1.5">
        <p className="text-xs text-muted-foreground">Profiles under &quot;{account}&quot;:</p>
        {tenants.map((t) => (
          <button
            key={t.username} type="button" disabled={busy}
            className="flex items-center justify-between rounded-md border px-3 py-2 text-left text-sm hover:bg-accent/50 disabled:opacity-50"
            onClick={() => pickTenant(t.username)}
          >
            <span>{t.username}</span>
            {t.is_active && <Check className="size-4 text-muted-foreground" />}
          </button>
        ))}
        {tenants.length === 0 && (
          <p className="text-sm text-muted-foreground">No profiles yet - add one from Settings once you're in.</p>
        )}
        {error && <p className="text-xs text-destructive">{error}</p>}
        <button type="button" className="mt-1 text-left text-xs text-muted-foreground underline" onClick={() => pickAccount('')}>
          Back
        </button>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-2.5">
      <p className="text-sm">
        Log in to <strong>{account}</strong>
      </p>
      <Input
        type="password" autoFocus placeholder="Password" value={password}
        onChange={(e) => setPassword(e.target.value)}
        onKeyDown={(e) => { if (e.key === 'Enter') logIn(); }}
      />
      <Button disabled={busy} onClick={logIn}>Log in</Button>
      <button type="button" className="text-xs text-muted-foreground underline" onClick={() => setAccount(null)}>Back</button>
      {error && <p className="text-xs text-destructive">{error}</p>}
    </div>
  );
}

function AdminSection() {
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function logIn() {
    setBusy(true);
    setError(null);
    try {
      await api.activateUser('admin', password || undefined);
      markLoginGatePassed();
      window.location.href = '/';
    } catch (e) {
      setError((e as Error).message || 'Could not log in');
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-col gap-2.5">
      <Input
        type="password" placeholder="Admin password (if one is set)" value={password}
        onChange={(e) => setPassword(e.target.value)}
        onKeyDown={(e) => { if (e.key === 'Enter') logIn(); }}
      />
      <Button disabled={busy} onClick={logIn}>Continue as admin</Button>
      {error && <p className="text-xs text-destructive">{error}</p>}
    </div>
  );
}

export function Login() {
  const [section, setSection] = useState<'user' | 'admin'>('user');

  return (
    <div className="flex min-h-screen items-center justify-center bg-background p-6">
      <Card className="w-full max-w-sm p-6">
        <div className="mb-5 flex items-center gap-2 text-lg font-semibold">
          <Wallet className="size-5 text-primary" />
          Budget Tracker
        </div>

        <div className="mb-4 flex gap-1 rounded-md bg-muted p-1">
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
        </div>

        {section === 'user' ? <AccountSection /> : <AdminSection />}
      </Card>
    </div>
  );
}
