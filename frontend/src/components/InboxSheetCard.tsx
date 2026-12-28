import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '../lib/api';
import type { InboxSheet } from '../lib/types';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Switch } from '@/components/ui/switch';

/** Account settings > Phone: the phone's entries over the internet, through
 *  one Sheet per account (app/phone_link/inbox_sheet.py). */
export function InboxSheetCard({ account }: { account: string }) {
  const queryClient = useQueryClient();
  const status = useQuery({ queryKey: ['inboxSheet'], queryFn: api.inboxSheet, refetchInterval: 60_000 });
  const set = (data: InboxSheet) => {
    queryClient.setQueryData(['inboxSheet'], data);
    queryClient.invalidateQueries({ queryKey: ['phoneInbox'] });
  };
  const [link, setLink] = useState('');
  const make = useMutation({ mutationFn: () => api.setInboxSheet(link.trim()), onSuccess: (d) => { set(d); setLink(''); } });
  const remove = useMutation({ mutationFn: api.removeInboxSheet, onSuccess: set });
  const auto = useMutation({ mutationFn: api.setInboxAuto, onSuccess: set });
  const check = useMutation({ mutationFn: api.checkInboxSheet, onSuccess: set });
  const d = status.data;
  const error = (make.error ?? remove.error ?? auto.error ?? check.error ?? status.error) as Error | null;
  const signin = d?.google === 'signin';

  return (
    <Card>
      <CardHeader>
        <CardTitle>Phone inbox Sheet</CardTitle>
        <CardDescription>
          One Sheet for all of {account}'s profiles. The phone adds what you send to it over the internet, so the phone and
          this computer don't need to be on the same Wi-Fi. This computer reads it every minute and puts the entries in
          the Phone queue, with the usual checks. Nothing but this computer writes into your real Sheets.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3 text-sm">
        {d?.sheet ? (
          <>
            <p>
              In use: <a className="underline" href={d.url ?? '#'} target="_blank" rel="noreferrer">open the inbox Sheet</a>.{' '}
              <span className="text-muted-foreground">
                {d.checked_at ? `Last read ${new Date(d.checked_at * 1000).toLocaleTimeString()}.` : 'Not read yet.'}
              </span>
            </p>
            {d.error && <p className="text-destructive">{d.error}</p>}
            <label className="flex items-start gap-3">
              <Switch checked={d.auto} disabled={auto.isPending} onCheckedChange={(on) => auto.mutate(on)} aria-label="Accept phone entries automatically" />
              <span>
                <span className="font-medium">Accept phone entries automatically</span>
                <span className="block text-xs text-muted-foreground">
                  Adds them to their profile without asking. One that looks like an entry already there still waits in the Phone queue.
                </span>
              </span>
            </label>
            <div className="flex flex-wrap gap-2.5">
              <Button size="sm" variant="outline" disabled={check.isPending} onClick={() => check.mutate()}>Read it now</Button>
              <Button size="sm" variant="outline" disabled={remove.isPending} onClick={() => remove.mutate()}>Stop using it</Button>
            </div>
          </>
        ) : signin ? (
          <div>
            <Button disabled={make.isPending} onClick={() => make.mutate()}>Make the inbox Sheet</Button>
            <p className="mt-2 text-xs text-muted-foreground">
              Made in the Google account {account} signed in with, and shared with the phone's view-only key if one is set,
              so a phone without Google sign-in can add to it too.
            </p>
          </div>
        ) : (
          <div className="flex flex-col gap-2">
            <ol className="list-decimal space-y-0.5 pl-5 text-xs text-muted-foreground">
              <li>In Google Sheets, make an empty spreadsheet (service accounts can't make files themselves).</li>
              <li>Share it as <b>Editor</b> with the writer key's address and with the reader key's address (both are above).</li>
              <li>Paste its link here. The reader key can then write to this one Sheet only, still view-only on your real ones.</li>
            </ol>
            <div className="flex flex-wrap gap-2">
              <Input className="min-w-0 flex-1 basis-64" placeholder="https://docs.google.com/spreadsheets/d/…" value={link}
                onChange={(e) => setLink(e.target.value)} aria-label="Inbox Sheet link" />
              <Button disabled={!link.trim() || make.isPending} onClick={() => make.mutate()}>Use this Sheet</Button>
            </div>
          </div>
        )}
        {error && <p className="text-destructive">{error.message}</p>}
      </CardContent>
    </Card>
  );
}
