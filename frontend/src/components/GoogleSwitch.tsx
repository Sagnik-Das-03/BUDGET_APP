import { useRef, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowRightLeft, FileKey2 } from 'lucide-react';
import { api } from '../lib/api';
import { codeNeeded } from '../lib/twoStep';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { CodeField } from '@/components/TwoStep';
import { WayBadge } from '@/components/GoogleSignIn';

/** Account settings: switch the account between a service account key and
 *  Google sign-in (backend app/sync/google_switch.py), both ways. */
export function GoogleSwitchCard() {
  const queryClient = useQueryClient();
  const state = useQuery({ queryKey: ['googleSwitch'], queryFn: api.googleSwitch });
  const [open, setOpen] = useState(false);
  const [password, setPassword] = useState('');
  const [code, setCode] = useState('');
  const [needCode, setNeedCode] = useState(false);
  const [key, setKey] = useState<{ name: string; text: string } | null>(null);
  const [error, setError] = useState('');
  const [done, setDone] = useState('');
  const fileRef = useRef<HTMLInputElement>(null);

  const way = state.data?.way;
  const toSignin = way === 'key';
  function reset() { setOpen(false); setPassword(''); setCode(''); setNeedCode(false); setKey(null); setError(''); }
  function failed(e: Error) {
    if (codeNeeded(e)) { setNeedCode(true); setError(''); } else setError(e.message);
  }
  const refreshAll = () => {
    for (const k of ['googleSwitch', 'googleMe', 'accountMe', 'syncConfig']) queryClient.invalidateQueries({ queryKey: [k] });
  };

  const signin = useMutation({
    mutationFn: async () => {
      await api.googleSwitchToSignin(password, needCode ? code : undefined);
      return api.googleStart();
    },
    // Google sends this browser back to the app; the switch finishes there.
    onSuccess: ({ url }) => { window.location.assign(url); },
    onError: (e: Error) => { failed(e); refreshAll(); },
  });
  const resume = useMutation({ mutationFn: api.googleStart, onSuccess: ({ url }) => { window.location.assign(url); }, onError: failed });
  const cancel = useMutation({ mutationFn: api.googleSwitchCancel, onSettled: refreshAll });
  const toKey = useMutation({
    mutationFn: () => api.googleSwitchToKey(key!.text, password, needCode ? code : undefined),
    onSuccess: (r) => {
      reset();
      setDone(`Switched. ${r.moved.length ? `${r.moved.join(', ')} keep${r.moved.length === 1 ? 's' : ''} the same Sheet${r.moved.length === 1 ? '' : 's'}, now with the key.` : ''}`);
      refreshAll();
    },
    onError: failed,
  });

  function onFile(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => setKey({ name: file.name, text: String(reader.result) });
    reader.readAsText(file);
    e.target.value = '';
  }

  if (!state.data) return null;
  const busy = signin.isPending || toKey.isPending;
  const withSheet = state.data.profiles.filter((p) => p.sheet).length;
  const ready = password.length > 0 && (!needCode || code.trim().length > 0) && (toSignin || key !== null);

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <ArrowRightLeft className="size-5" aria-hidden="true" /> How this account reaches Google <WayBadge way={way} />
        </CardTitle>
        <CardDescription>
          {toSignin
            ? 'With a service account key now. Switching to Google sign-in makes a new Sheet in your Drive for each profile, filled from the app; the old Sheets stay as they are.'
            : 'With Google sign-in now. Switching to a service account key keeps the same Sheets: the app shares each one with the key first.'}
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        {done && <p className="text-sm text-emerald-700 dark:text-emerald-400" role="status">{done}</p>}

        {state.data.pending && toSignin && !open && (
          <div className="flex flex-wrap items-center gap-2 rounded-lg border border-sky-500/40 bg-sky-500/5 p-3 text-sm">
            <span className="flex-1 basis-60">Every profile is synced. Sign in with Google to finish the switch.</span>
            <Button disabled={resume.isPending} onClick={() => resume.mutate()}>Continue to Google</Button>
            <Button variant="ghost" onClick={() => cancel.mutate()}>Keep the key</Button>
          </div>
        )}

        {!open && !(state.data.pending && toSignin) && (
          <div>
            <Button variant="outline" disabled={toSignin && !state.data.client_configured} onClick={() => { setOpen(true); setDone(''); }}>
              {toSignin ? 'Switch to Google sign-in' : 'Switch to a service account key'}
            </Button>
            {toSignin && !state.data.client_configured && (
              <p className="mt-1.5 text-sm text-muted-foreground">Admin has to set the Google sign-in client first (Admin &gt; Google sign-in).</p>
            )}
          </div>
        )}

        {open && (
          <div className="flex flex-col gap-3 rounded-lg border p-3">
            {toSignin ? (
              <ol className="list-decimal space-y-1 pl-5 text-sm">
                <li>Every profile with a Sheet ({withSheet}) is synced now, so what you typed in the old Sheets comes in. A conflict or a profile that can't sync stops the switch.</li>
                <li>Google's sign-in opens: pick the Google account whose Drive gets the Sheets.</li>
                <li>Then each profile gets a new Sheet, filled at the next sync. The old ones are left as they were.</li>
              </ol>
            ) : (
              <>
                <ol className="list-decimal space-y-1 pl-5 text-sm">
                  <li>Choose the writer key file (see Connecting Google Sheets).</li>
                  <li>The app shares each profile's Sheet with the key, as an editor, and checks the key can open every one.</li>
                  <li>Then the key replaces the sign-in. The view-only key and the phone stay as they are.</li>
                </ol>
                {(state.data.same_google ?? []).length > 0 && (
                  <p className="text-sm text-muted-foreground">
                    {state.data.same_google.join(', ')} use{state.data.same_google.length === 1 ? 's' : ''} the same Google account,
                    so the sign-in is only forgotten here, not ended at Google.
                  </p>
                )}
                <div className="flex items-center gap-2">
                  <input ref={fileRef} type="file" accept="application/json,.json" className="hidden" onChange={onFile} aria-label="Service account key file" />
                  <Button variant="outline" size="sm" onClick={() => fileRef.current?.click()}><FileKey2 className="size-4" /> Choose key file</Button>
                  <span className="truncate text-sm text-muted-foreground">{key?.name ?? 'No file chosen'}</span>
                </div>
              </>
            )}
            <div className="flex flex-wrap items-end gap-2">
              <div className="flex flex-col gap-1">
                <Label htmlFor="google-switch-password">Your password</Label>
                <Input id="google-switch-password" type="password" className="w-56" value={password}
                  onChange={(e) => setPassword(e.target.value)} disabled={busy} />
              </div>
              {needCode && <CodeField id="google-switch-code" value={code} onChange={setCode} />}
              <Button disabled={!ready || busy} onClick={() => (toSignin ? signin : toKey).mutate()}>
                {busy ? (toSignin ? 'Syncing…' : 'Switching…') : toSignin ? 'Sync and sign in' : 'Switch'}
              </Button>
              <Button variant="ghost" disabled={busy} onClick={reset}>Cancel</Button>
            </div>
          </div>
        )}

        {error && <p className="text-sm text-destructive" role="alert">{error}</p>}
      </CardContent>
    </Card>
  );
}
