import { useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { api } from '../lib/api';
import { markLoginGatePassed } from '../lib/loginGate';
import { Button } from '@/components/ui/button';
import { Checkbox } from '@/components/ui/checkbox';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';

/** "Asha Roy" -> "Asha-Roy": the server takes letters, digits, - and _ only. */
export function accountName(typed: string): string {
  return typed.trim().normalize('NFD').replace(/[\u0300-\u036f]/g, '')
    .replace(/[^A-Za-z0-9_]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 32).replace(/-+$/, '');
}

const EXAMPLE = 'Example';

/** The first start, before there is any account: one name, and in. Makes the
 *  account and its first profile, instead of a trip through the admin page. */
export function Welcome() {
  const queryClient = useQueryClient();
  const [typed, setTyped] = useState('');
  const [example, setExample] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const name = accountName(typed);

  async function begin() {
    if (!name || busy) return;
    setBusy(true);
    setError(null);
    try {
      await api.createAccount(name);
      await api.accountLogin(name, '');
      await api.createTenant(name, 'Personal');
      if (example) await api.createTenant(name, EXAMPLE, { seedDemoData: true });
      await api.activateUser(example ? EXAMPLE : 'Personal');
      markLoginGatePassed();
      window.location.href = '/';
    } catch (e) {
      setError((e as Error).message || 'Could not start');
      setBusy(false);
      // Once the account exists, the usual login takes over from here.
      queryClient.invalidateQueries({ queryKey: ['loginAccounts'] });
    }
  }

  return (
    <div className="flex flex-col gap-4">
      <div>
        <h1 className="text-base font-semibold">Welcome</h1>
        <p className="mt-1 text-sm text-muted-foreground">Everything you add stays on this computer, unless you connect Google Sheets later.</p>
      </div>
      <div className="flex flex-col gap-1.5">
        <Label htmlFor="welcome-name">Your name</Label>
        <Input id="welcome-name" autoFocus value={typed} maxLength={60}
          onChange={(e) => setTyped(e.target.value)}
          onKeyDown={(e) => { if (e.key === 'Enter') begin(); }} />
        {typed.trim() && !name && <p className="text-xs text-muted-foreground">Use English letters or digits.</p>}
        {name && name !== typed.trim() && <p className="text-xs text-muted-foreground">You'll log in as {name}.</p>}
      </div>
      <label className="flex items-start gap-2 text-sm">
        <Checkbox className="mt-0.5" checked={example} onCheckedChange={(v) => setExample(v === true)} />
        <span>Show me around with made-up data
          <span className="block text-xs text-muted-foreground">In a profile of its own, apart from yours.</span>
        </span>
      </label>
      <Button disabled={!name || busy} onClick={begin}>{busy ? 'Setting up...' : 'Start'}</Button>
      {error && <p className="text-xs text-destructive">{error}</p>}
    </div>
  );
}
