import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Copy, KeyRound, ShieldCheck } from 'lucide-react';
import { api, type TwoStepWho } from '../lib/api';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';

/** A box for the 6-digit code (or a recovery code). */
export function CodeField({ id, value, onChange, onEnter, autoFocus = true, appOnly = false }: {
  id: string; value: string; onChange: (v: string) => void; onEnter?: () => void; autoFocus?: boolean;
  appOnly?: boolean; // setting it up: a recovery code doesn't exist yet
}) {
  return (
    <div className="flex flex-col gap-1">
      <Label htmlFor={id}>Code from your authenticator app</Label>
      <Input
        id={id} autoFocus={autoFocus} autoComplete="one-time-code" inputMode="text" maxLength={12}
        placeholder={appOnly ? '123456' : '123456 or a recovery code'} className="font-mono tracking-widest" value={value}
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={(e) => { if (e.key === 'Enter' && value.trim()) onEnter?.(); }}
      />
    </div>
  );
}

function RecoveryCodes({ codes, onDone }: { codes: string[]; onDone: () => void }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="flex flex-col gap-3 rounded-lg border border-emerald-500/40 bg-emerald-500/5 p-3">
      <p className="text-sm">
        <strong>Save these recovery codes</strong> somewhere safe, away from this computer. Each one works once, instead of a code
        from the app, if you lose your phone. They won't be shown again.
      </p>
      <ul className="grid grid-cols-2 gap-1 font-mono text-sm sm:grid-cols-5" aria-label="Recovery codes">
        {codes.map((c) => <li key={c} className="rounded bg-muted px-2 py-1 text-center">{c}</li>)}
      </ul>
      <div className="flex gap-2">
        <Button variant="outline" size="sm" onClick={async () => { await navigator.clipboard.writeText(codes.join('\n')); setCopied(true); }}>
          <Copy className="size-4" /> {copied ? 'Copied' : 'Copy'}
        </Button>
        <Button size="sm" onClick={onDone}>I saved them</Button>
      </div>
    </div>
  );
}

/** Account settings and Admin: turn two-step login on or off, new recovery codes. */
export function TwoStepCard({ who, hasPassword }: { who: TwoStepWho; hasPassword: boolean }) {
  const queryClient = useQueryClient();
  const key = ['twoStep', who === 'admin' ? 'admin' : who.account];
  const status = useQuery({ queryKey: key, queryFn: () => api.twoStepStatus(who) });
  const [step, setStep] = useState<'idle' | 'password' | 'scan' | 'off' | 'recovery'>('idle');
  const [password, setPassword] = useState('');
  const [code, setCode] = useState('');
  const [setup, setSetup] = useState<{ secret: string; svg: string } | null>(null);
  const [codes, setCodes] = useState<string[] | null>(null);
  const [error, setError] = useState('');

  function reset(next: typeof step = 'idle') {
    setStep(next); setPassword(''); setCode(''); setError(''); setSetup(null);
  }
  const fail = (e: Error) => setError(e.message);

  const start = useMutation({
    mutationFn: async () => {
      const made = await api.twoStepStart(who, password);
      const QR = await import('qrcode');
      return { secret: made.secret, svg: await QR.toString(made.uri, { type: 'svg', margin: 2, errorCorrectionLevel: 'M' }) };
    },
    onSuccess: (s) => { setSetup(s); setStep('scan'); setError(''); setPassword(''); },
    onError: fail,
  });
  const confirm = useMutation({
    mutationFn: () => api.twoStepConfirm(who, code),
    onSuccess: (d) => { queryClient.setQueryData(key, d); setCodes(d.recovery_codes); reset(); },
    onError: fail,
  });
  const off = useMutation({
    mutationFn: () => api.twoStepOff(who, password, code),
    onSuccess: (d) => { queryClient.setQueryData(key, d); reset(); },
    onError: fail,
  });
  const recovery = useMutation({
    mutationFn: () => api.twoStepRecovery(who, password, code),
    onSuccess: (d) => { queryClient.setQueryData(key, d); setCodes(d.recovery_codes); reset(); },
    onError: fail,
  });

  const on = status.data?.on ?? false;
  const passwordBox = (
    <div className="flex flex-col gap-1">
      <Label htmlFor="two-step-password">{who === 'admin' ? 'Admin password' : 'Your password'}</Label>
      <Input id="two-step-password" type="password" autoFocus className="w-56" value={password} onChange={(e) => setPassword(e.target.value)} />
    </div>
  );

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          {on ? <ShieldCheck className="size-5 text-emerald-600 dark:text-emerald-400" aria-hidden="true" /> : <KeyRound className="size-5" aria-hidden="true" />}
          Two-step login {on && <span className="rounded-full bg-emerald-500/15 px-2 py-0.5 text-xs font-medium text-emerald-700 dark:text-emerald-400">On</span>}
        </CardTitle>
        <CardDescription>
          {on
            ? `Logging in, linking a phone and resetting a forgotten password ask for a code from your authenticator app. ${status.data?.recovery_left ?? 0} recovery codes left.`
            : 'After the password, also ask for a 6-digit code from an authenticator app on your phone (any app that reads TOTP QR codes). A stolen password alone is then not enough, and you can reset a forgotten password on this computer.'}
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        {codes && <RecoveryCodes codes={codes} onDone={() => setCodes(null)} />}

        {step === 'idle' && !codes && (
          <div className="flex flex-wrap gap-2">
            {on ? (
              <>
                <Button variant="outline" onClick={() => reset('recovery')}>New recovery codes</Button>
                <Button variant="outline" onClick={() => reset('off')}>Turn off</Button>
              </>
            ) : (
              <Button disabled={!hasPassword || status.isLoading} onClick={() => reset('password')}>Turn on</Button>
            )}
            {!on && !hasPassword && <p className="self-center text-sm text-muted-foreground">Set a password first.</p>}
          </div>
        )}

        {step === 'password' && (
          <div className="flex flex-wrap items-end gap-2">
            {passwordBox}
            <Button disabled={start.isPending} onClick={() => start.mutate()}>Next</Button>
            <Button variant="ghost" onClick={() => reset()}>Cancel</Button>
          </div>
        )}

        {step === 'scan' && setup && (
          <div className="flex flex-wrap items-start gap-4">
            {/* Dark on white whatever the theme: that's what scanners read best. */}
            <div className="size-44 shrink-0 rounded-lg bg-white p-1 [&>svg]:size-full" role="img"
              aria-label="QR code for your authenticator app" dangerouslySetInnerHTML={{ __html: setup.svg }} />
            <div className="flex min-w-0 flex-1 basis-64 flex-col gap-2">
              <p className="text-sm">Scan this with your authenticator app, then type the code it shows.</p>
              <p className="text-xs text-muted-foreground">
                Can't scan? Enter this key in the app: <code className="break-all rounded bg-muted px-1 font-mono">{setup.secret}</code>
              </p>
              <div className="flex flex-wrap items-end gap-2">
                <CodeField id="two-step-first-code" appOnly value={code} onChange={setCode} onEnter={() => confirm.mutate()} />
                <Button disabled={!code.trim() || confirm.isPending} onClick={() => confirm.mutate()}>Turn on</Button>
                <Button variant="ghost" onClick={() => reset()}>Cancel</Button>
              </div>
            </div>
          </div>
        )}

        {(step === 'off' || step === 'recovery') && (
          <div className="flex flex-wrap items-end gap-2">
            {passwordBox}
            <CodeField id="two-step-code" value={code} onChange={setCode} autoFocus={false}
              onEnter={() => (step === 'off' ? off : recovery).mutate()} />
            <Button disabled={!code.trim() || off.isPending || recovery.isPending}
              variant={step === 'off' ? 'destructive' : 'default'} onClick={() => (step === 'off' ? off : recovery).mutate()}>
              {step === 'off' ? 'Turn off' : 'Make new codes'}
            </Button>
            <Button variant="ghost" onClick={() => reset()}>Cancel</Button>
          </div>
        )}

        {error && <p className="text-sm text-destructive" role="alert">{error}</p>}
      </CardContent>
    </Card>
  );
}

/** The login screen, on this computer: a new password with a code from the app. */
export function ForgotPassword({ who, onDone, onBack }: { who: TwoStepWho; onDone: () => void; onBack: () => void }) {
  const [code, setCode] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  async function save() {
    setBusy(true);
    setError('');
    try {
      await api.twoStepReset(who, code, password);
      onDone();
    } catch (e) {
      setError((e as Error).message);
    }
    setBusy(false);
  }

  return (
    <div className="flex flex-col gap-2.5">
      <p className="text-sm">
        With two-step login on, a code from your authenticator app (or a recovery code) sets a new password. This works only on
        the computer the app runs on.
      </p>
      <CodeField id="reset-code" value={code} onChange={setCode} />
      <div className="flex flex-col gap-1">
        <Label htmlFor="reset-password">New password (8 characters or more)</Label>
        <Input id="reset-password" type="password" value={password} onChange={(e) => setPassword(e.target.value)}
          onKeyDown={(e) => { if (e.key === 'Enter' && code.trim() && password.length >= 8) save(); }} />
      </div>
      <Button disabled={busy || !code.trim() || password.length < 8} onClick={save}>Set new password</Button>
      <button type="button" className="text-xs text-muted-foreground underline" onClick={onBack}>Back</button>
      {error && <p className="text-xs text-destructive" role="alert">{error}</p>}
    </div>
  );
}
