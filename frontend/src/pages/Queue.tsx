import { useEffect, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { FileLock2, Monitor, Plus, Search, Send, X } from 'lucide-react';
import { api } from '../lib/api';
import { fmtMoneyExact } from '../lib/format';
import type { PhoneQueue, QueueState } from '../lib/types';
import { PhoneRadar } from '../components/PhoneRadar';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group';

const WAIT = 'bg-amber-500/15 text-amber-700 dark:text-amber-400';
const STATE: Record<QueueState, { label: string; className: string }> = {
  waiting: { label: 'On this phone', className: 'bg-muted text-muted-foreground' },
  sent: { label: 'Sending', className: WAIT },
  delivered: { label: 'Waiting for your yes on the desktop', className: WAIT },
  filed: { label: 'Sent as a file', className: WAIT },
  added: { label: 'Added', className: 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-400' },
  declined: { label: 'Declined', className: 'bg-destructive/10 text-destructive' },
};

declare global {
  // The phone app's share menu (android/.../Dashboard.kt); absent in a browser.
  interface Window { BudgetApp?: { shareFile(name: string, base64: string): boolean } }
}

/** The phone app's share menu, a browser's, or else a download. */
async function hand(file: File): Promise<void> {
  if (window.BudgetApp) {
    const bytes = new Uint8Array(await file.arrayBuffer());
    let text = '';
    for (let i = 0; i < bytes.length; i += 0x8000) text += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
    if (window.BudgetApp.shareFile(file.name, btoa(text))) return;
  }
  if (navigator.canShare?.({ files: [file] })) {
    try {
      await navigator.share({ files: [file] });
      return;
    } catch (e) {
      if ((e as Error).name === 'AbortError') return;
    }
  }
  const url = URL.createObjectURL(file);
  const a = Object.assign(document.createElement('a'), { href: url, download: file.name });
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

const today = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
};

export function Queue() {
  const queryClient = useQueryClient();
  const queue = useQuery({
    queryKey: ['phoneQueue'], queryFn: api.phoneQueue, retry: false,
    refetchInterval: (q) => ((q.state.data?.link.seconds_left ?? 0) > 0 ? 2000 : false),
  });
  const onSuccess = (d: PhoneQueue) => queryClient.setQueryData(['phoneQueue'], d);
  const search = useMutation({ mutationFn: api.queueSearch, onSuccess });
  const send = useMutation({ mutationFn: api.queueSend, onSuccess });
  const remove = useMutation({ mutationFn: api.queueRemove, onSuccess });
  const asFile = useMutation({
    mutationFn: async () => {
      const { file, queue } = await api.queueFile();
      onSuccess(queue);
      await hand(file);
    },
  });
  const data = queue.data;
  const waiting = data?.items.filter((i) => i.state === 'waiting').length ?? 0;
  const fileable = data?.items.filter((i) => ['waiting', 'sent', 'filed'].includes(i.state)).length ?? 0;
  const looking = (data?.link.seconds_left ?? 0) > 0;
  const connected = looking && !!data?.link.nearby;
  const error = search.error ?? send.error ?? remove.error ?? asFile.error;

  return (
    <div className="mx-auto flex max-w-2xl flex-col gap-4">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Queue</h1>
        <p className="text-sm text-muted-foreground">
          Note it down here, send it to your desktop when both are on the same Wi-Fi. It counts once you accept it there.
        </p>
      </div>
      {queue.isError && <Card><CardContent className="text-sm text-destructive">{(queue.error as Error).message}</CardContent></Card>}
      {data && (
        <>
          <AddForm data={data} onAdded={onSuccess} />
          <Card>
            <CardContent className="flex flex-wrap items-center gap-4">
              <PhoneRadar icon={Monitor} looking={looking} found={connected} />
              <div className="min-w-0 flex-1 basis-40">
                <div className="truncate font-semibold">{data.link.desktop || 'No desktop linked'}</div>
                <p className="text-sm text-muted-foreground">
                  {!data.link.desktop ? 'Open the Budget Tracker app on this phone and tap "Link a desktop". You only do this once.'
                    : connected ? 'Connected'
                    : looking ? 'Looking. Press "Look for phone" on the desktop\'s Phone page too.'
                    : 'Not looking'}
                </p>
              </div>
              {connected ? (
                <Button disabled={!waiting || send.isPending} onClick={() => send.mutate()}>
                  <Send className="size-4" /> {waiting ? `Send ${waiting}` : 'Nothing to send'}
                </Button>
              ) : data.link.desktop && looking ? (
                <Button variant="outline" onClick={() => search.mutate(false)}>Stop</Button>
              ) : data.link.desktop ? (
                <Button variant="outline" disabled={search.isPending} onClick={() => search.mutate(true)}><Search className="size-4" /> Look for desktop</Button>
              ) : null}
              {error && <p className="w-full text-sm text-destructive">{(error as Error).message}</p>}
            </CardContent>
            {data.link.desktop && (
              <CardContent className="flex flex-wrap items-center gap-3 border-t pt-4">
                <p className="min-w-0 flex-1 basis-48 text-sm text-muted-foreground">
                  Wi-Fi keeps them apart? Send a locked file by WhatsApp, mail or Bluetooth, and import it on the desktop's Phone page. Only {data.link.desktop} can open it.
                </p>
                <Button variant="outline" disabled={!fileable || asFile.isPending} onClick={() => asFile.mutate()}>
                  <FileLock2 className="size-4" /> {fileable ? `Send ${fileable} as a file` : 'Nothing to send'}
                </Button>
              </CardContent>
            )}
          </Card>
          {data.items.length > 0 && (
            <Card className="gap-0 divide-y py-0">
              {data.items.map((i) => (
                <div key={i.id} className="flex items-center gap-3 px-4 py-3">
                  <div className="min-w-0 flex-1">
                    <div className="truncate font-medium">{i.description}</div>
                    <div className="truncate text-xs text-muted-foreground">{i.date} · {i.category} · {i.profile}</div>
                    <Badge className={`mt-1 ${STATE[i.state].className}`}>{STATE[i.state].label}</Badge>
                  </div>
                  <span className="tabular-nums">{i.transaction_type === 'Income' ? '+' : ''}{fmtMoneyExact(i.amount, data.profiles.find((p) => p.name === i.profile)?.currency)}</span>
                  {i.state !== 'delivered' && (
                    <Button variant="ghost" size="icon" aria-label={`Remove ${i.description}`} onClick={() => remove.mutate(i.id)}><X className="size-4" /></Button>
                  )}
                </div>
              ))}
            </Card>
          )}
        </>
      )}
    </div>
  );
}

function AddForm({ data, onAdded }: { data: PhoneQueue; onAdded: (d: PhoneQueue) => void }) {
  const users = useQuery({ queryKey: ['users'], queryFn: () => api.listUsers() });
  const active = users.data?.find((u) => u.is_active)?.username;
  const [chosen, setChosen] = useState('');
  const [type, setType] = useState<'Expense' | 'Income'>('Expense');
  const [category, setCategory] = useState('');
  const [account, setAccount] = useState('');
  const [date, setDate] = useState(today);
  const [description, setDescription] = useState('');
  const [amount, setAmount] = useState('');

  const profile = data.profiles.find((p) => p.name === chosen) ?? data.profiles.find((p) => p.name === active) ?? data.profiles[0];
  const categories = profile?.categories ?? [];
  // Each profile has its own list; keep the choice only where it exists.
  const known = categories.some((c) => c.name === category) ? category : '';

  // What this profile filed the same description under before. Choosing one by hand wins.
  const typed = description.trim();
  const [asked, setAsked] = useState('');
  useEffect(() => {
    const timer = setTimeout(() => setAsked(typed), 300);
    return () => clearTimeout(timer);
  }, [typed]);
  const memory = useQuery({
    queryKey: ['queueCategory', profile?.name, asked, type], queryFn: () => api.queueCategory(profile.name, asked, type),
    enabled: !known && !!profile && asked.length >= 3, staleTime: 60_000, retry: false,
  });
  const remembered = asked === typed && categories.some((c) => c.name === memory.data?.category) ? memory.data!.category : '';
  const picked = known || remembered || (type === 'Income' ? categories.find((c) => c.is_income)?.name ?? '' : '');
  const ready = !!profile && !!picked && !!description.trim() && Number(amount) > 0 && !!date;

  const add = useMutation({
    mutationFn: () => api.queueAdd(profile.name, {
      date, description: description.trim(), amount: Number(amount), transaction_type: type, category: picked,
      account: profile.accounts.includes(account) ? account : null,
    }),
    onSuccess: (d) => { onAdded(d); setDescription(''); setAmount(''); setCategory(''); },
  });

  return (
    <Card>
      <CardContent>
        <form className="grid grid-cols-2 gap-3" onSubmit={(e) => { e.preventDefault(); if (ready && !add.isPending) add.mutate(); }}>
          <ToggleGroup type="single" variant="outline" value={type} onValueChange={(v) => v && setType(v as typeof type)} className="col-span-2 w-full">
            <ToggleGroupItem value="Expense" className="flex-1">Expense</ToggleGroupItem>
            <ToggleGroupItem value="Income" className="flex-1">Income</ToggleGroupItem>
          </ToggleGroup>
          <div className="col-span-2 flex flex-col gap-1.5">
            <Label htmlFor="q-description">Description</Label>
            <Input id="q-description" maxLength={255} value={description} onChange={(e) => setDescription(e.target.value)} />
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="q-amount">Amount{profile ? ` (${profile.currency.symbol.trim()})` : ''}</Label>
            <Input id="q-amount" type="number" inputMode="decimal" step="0.01" min="0" value={amount} onChange={(e) => setAmount(e.target.value)} />
          </div>
          <div className="flex min-w-0 flex-col gap-1.5">
            <Label htmlFor="q-date">Date</Label>
            <Input id="q-date" type="date" value={date} onChange={(e) => setDate(e.target.value)} />
          </div>
          <Choice id="q-profile" label="Profile" value={profile?.name ?? ''} onChange={setChosen} options={data.profiles.map((p) => p.name)} />
          <Choice id="q-category" label="Category" value={picked} onChange={setCategory} options={categories.map((c) => c.name)} placeholder="Choose…" />
          {!known && remembered && (
            <p className="col-span-2 -mt-1 text-xs text-muted-foreground">Category picked from your past transactions.</p>
          )}
          {profile && profile.accounts.length > 1 && (
            <div className="col-span-2">
              <Choice id="q-account" label="Account" value={profile.accounts.includes(account) ? account : ''} onChange={setAccount} options={profile.accounts} placeholder="The usual one" />
            </div>
          )}
          <Button type="submit" className="col-span-2" disabled={!ready || add.isPending}><Plus className="size-4" /> Add to queue</Button>
          {add.isError && <p className="col-span-2 text-sm text-destructive">{(add.error as Error).message}</p>}
        </form>
      </CardContent>
    </Card>
  );
}

function Choice({ id, label, value, onChange, options, placeholder }: {
  id: string; label: string; value: string; onChange: (v: string) => void; options: string[]; placeholder?: string;
}) {
  return (
    <div className="flex min-w-0 flex-col gap-1.5">
      <Label htmlFor={id}>{label}</Label>
      <Select value={value} onValueChange={onChange}>
        <SelectTrigger id={id} className="w-full"><SelectValue placeholder={placeholder} /></SelectTrigger>
        <SelectContent>{options.map((o) => <SelectItem key={o} value={o}>{o}</SelectItem>)}</SelectContent>
      </Select>
    </div>
  );
}
