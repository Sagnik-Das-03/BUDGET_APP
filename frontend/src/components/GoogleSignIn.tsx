import { useRef } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '../lib/api';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';

/** Account settings, for an account admin made to sign in with Google
 *  (app/security/google_signin.py): in place of the Google keys card. */
export function GoogleSignInCard({ account }: { account: string }) {
  const queryClient = useQueryClient();
  const me = useQuery({ queryKey: ['googleMe'], queryFn: api.googleMe });
  const refresh = () => queryClient.invalidateQueries({ queryKey: ['googleMe'] });
  const start = useMutation({
    mutationFn: api.googleStart,
    // Google sends this browser back to the app when it's done.
    onSuccess: ({ url }) => { window.location.assign(url); },
  });
  const sheets = useMutation({ mutationFn: api.googleMakeSheets, onSettled: refresh });
  const signOut = useMutation({ mutationFn: api.googleSignOut, onSettled: refresh });
  const d = me.data;
  const error = (start.error ?? sheets.error ?? signOut.error ?? me.error) as Error | null;

  return (
    <Card id="google-keys">
      <CardHeader>
        <CardTitle>Google</CardTitle>
        <CardDescription>
          {account} signs in with a Google account: each of its profiles gets a Sheet of its own in that Google Drive,
          and the app can reach only the Sheets it made. Sign in on this computer.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3 text-sm">
        {d && !d.configured && (
          <p className="text-amber-700 dark:text-amber-400">Google sign-in isn't set up yet: admin adds the sign-in client on the Admin page.</p>
        )}
        {d?.signed_in ? (
          <>
            <p>Signed in{d.email ? <> as <b className="font-semibold">{d.email}</b></> : ''}.</p>
            {(d.without_sheet.length > 0 || d.not_shared.length > 0) && (
              <div className="flex flex-wrap items-center gap-2.5">
                <span className="text-muted-foreground">
                  {d.without_sheet.length > 0
                    ? <>No Sheet yet: {d.without_sheet.join(', ')}.</>
                    : <>The phone's view-only key can't read these yet: {d.not_shared.join(', ')}.</>}
                </span>
                <Button size="sm" disabled={sheets.isPending} onClick={() => sheets.mutate()}>
                  {d.without_sheet.length > 0 ? 'Make their Sheets' : 'Share with the phone'}
                </Button>
              </div>
            )}
            <div className="flex flex-wrap gap-2.5">
              <Button variant="outline" disabled={start.isPending || !d.configured} onClick={() => start.mutate()}>Sign in again</Button>
              <Button variant="outline" disabled={signOut.isPending} onClick={() => signOut.mutate()}>Sign out</Button>
            </div>
            <p className="text-xs text-muted-foreground">
              Signing out stops syncing here. To cut the app off completely, remove it under your Google account's
              third-party access too.
            </p>
          </>
        ) : (
          <div>
            <Button disabled={start.isPending || !d?.configured} onClick={() => start.mutate()}>Sign in with Google</Button>
            <p className="mt-2 text-xs text-muted-foreground">
              Your old Sheets, if any, stay as they are; the new ones fill in from the app at the next sync.
            </p>
          </div>
        )}
        {error && <p className="text-destructive">{error.message}</p>}
      </CardContent>
    </Card>
  );
}

/** Admin page: the Google Cloud "Desktop app" client that Google sign-in uses. */
export function GoogleClientCard() {
  const queryClient = useQueryClient();
  const picker = useRef<HTMLInputElement>(null);
  const status = useQuery({ queryKey: ['googleClient'], queryFn: api.googleClient });
  const set = (data: { configured: boolean; client: string | null }) => queryClient.setQueryData(['googleClient'], data);
  const upload = useMutation({ mutationFn: api.setGoogleClient, onSuccess: set });
  const clear = useMutation({ mutationFn: api.clearGoogleClient, onSuccess: set });
  const error = (upload.error ?? clear.error) as Error | null;
  return (
    <Card className="p-4">
      <h2 className="mb-1 text-sm font-semibold">Google sign-in client</h2>
      <p className="mb-3 text-xs text-muted-foreground">
        For accounts made to sign in with Google. In Google Cloud: Google Auth Platform, Clients, create a Desktop app
        client, and upload its file here. Kept encrypted on this computer.
      </p>
      <p className="mb-2 text-sm">{status.data?.configured ? <>Set: <code>{status.data.client}</code></> : 'Not set.'}</p>
      <div className="flex flex-wrap items-center gap-2">
        <Button size="sm" disabled={upload.isPending} onClick={() => picker.current?.click()}>
          {status.data?.configured ? 'Replace file' : 'Upload file'}
        </Button>
        <input ref={picker} type="file" accept=".json,application/json" hidden aria-label="Google sign-in client file"
          onChange={async (e) => { const f = e.target.files?.[0]; if (f) upload.mutate(await f.text()); e.target.value = ''; }} />
        {status.data?.configured && (
          <Button size="sm" variant="outline" disabled={clear.isPending} onClick={() => clear.mutate()}>Remove</Button>
        )}
      </div>
      {error && <p className="mt-2 text-xs text-destructive">{error.message}</p>}
    </Card>
  );
}
