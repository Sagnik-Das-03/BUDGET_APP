import { useEffect, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { CalendarClock, FileLock2, Monitor, Plus, Search, Send, X } from 'lucide-react';
import { api } from '../lib/api';
import { todayValue } from '../lib/dates';
import { fmtMoneyExact } from '../lib/format';
import { CHANGE_LABELS, changedFields } from '../lib/phoneChanges';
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
          {data?.inbox
            ? 'Note it down here and send it: it goes to your desktop over the internet. It counts once the desktop adds it.'
            : 'Note it down here, send it to your desktop when both are on the same Wi-Fi. It counts once you accept it there.'}
        </p>
      </div>
      {queue.isError && <Card><CardContent className="text-sm text-destructive">{(queue.error as Error).message}</CardContent></Card>}
      {data && (
        <>
          {data.due.length > 0 && <DueNow data={data} onAnswered={onSuccess} />}
          <AddForm data={data} onAdded={onSuccess} />
          <Card>
            <CardContent className="flex flex-wrap items-center gap-4">
              <PhoneRadar icon={Monitor} looking={looking} found={connected} />
              <div className="min-w-0 flex-1 basis-40">
                <div className="truncate font-semibold">{data.link.desktop || 'No desktop linked'}</div>
                <p className="text-sm text-muted-foreground">
                  {!data.link.desktop ? 'In the Budget Tracker app on this phone, open Devices and tap "Scan QR code". You only do this once.'
                    : data.inbox && !connected ? 'Sends over the internet, through your inbox Sheet'
                    : connected ? 'Connected'
                    : looking ? 'Looking. Press "Look for phone" on the desktop too (Account settings or Phone queue).'
                    : 'Not looking'}
                </p>
              </div>
              {connected || data.inbox ? (
                <Button disabled={!waiting || send.isPending} onClick={() => send.mutate()}>
                  <Send className="size-4" /> {waiting ? `Send ${waiting}` : 'Nothing to send'}
                </Button>
              ) : data.link.desktop && looking ? (
                <Button variant="outline" onClick={() => search.mutate(false)}>Stop</Button>
              ) : data.link.desktop ? (
                <Button variant="outline" disabled={search.isPending} onClick={() => search.mutate(true)}><Search className="size-4" /> Look for desktop</Button>
              ) : null}
              {error && <p className="w-full text-sm text-destructive">{(error as Error).message}</p>}
              {data.link.desktop && !data.inbox && (
                <p className="w-full text-xs text-muted-foreground">
                  No inbox Sheet yet. To send from anywhere, without the Wi-Fi, set one up on the computer
                  (Account settings, Phone). Signed in with Google here, the phone finds it by itself on its next
                  refresh; otherwise connect to the computer once on the Wi-Fi.
                </p>
              )}
            </CardContent>
            {data.link.desktop && (
              <CardContent className="flex flex-wrap items-center gap-3 border-t pt-4">
                <p className="min-w-0 flex-1 basis-48 text-sm text-muted-foreground">
                  Wi-Fi keeps them apart? Send a locked file by WhatsApp, mail or Bluetooth, and import it on the desktop's Phone queue page. Only {data.link.desktop} can open it.
                </p>
                <Button variant="outline" disabled={!fileable || asFile.isPending} onClick={() => asFile.mutate()}>
                  <FileLock2 className="size-4" /> {fileable ? `Send ${fileable} as a file` : 'Nothing to send'}
                </Button>
              </CardContent>
            )}
          </Card>
          {data.items.length > 0 && (
            <Card className="gap-0 divide-y py-0">
              {data.items.map((i) => {
                const money = data.profiles.find((p) => p.name === i.profile)?.currency;
                const c = i.change;
                const name = c ? c.before.description : i.description;
                return (
                <div key={i.id} className="flex items-center gap-3 px-4 py-3">
                  <div className="min-w-0 flex-1">
                    <div className="truncate font-medium">{c ? `${c.kind === 'delete' ? 'Delete' : 'Edit'}: ${name}` : name}</div>
                    <div className="truncate text-xs text-muted-foreground">
                      {c?.after
                        ? changedFields(c.before, c.after).map((k) => `${CHANGE_LABELS[k]} ${k === 'amount' ? fmtMoneyExact(c.after!.amount, money) : c.after![k]}`).join(' · ')
                        : `${(c?.before ?? i).date} · ${(c?.before ?? i).category} · ${i.profile}`}
                    </div>
                    <Badge className={`mt-1 ${STATE[i.state].className}`}>{c && i.state === 'added' ? 'Done' : STATE[i.state].label}</Badge>
                  </div>
                  {!c && <span className="tabular-nums">{i.transaction_type === 'Income' ? '+' : ''}{fmtMoneyExact(i.amount, money)}</span>}
                  {i.state !== 'delivered' && (
                    <Button variant="ghost" size="icon" aria-label={`Remove ${name}`} onClick={() => remove.mutate(i.id)}><X className="size-4" /></Button>
                  )}
                </div>
                );
              })}
            </Card>
          )}
        </>
      )}
    </div>
  );
}

const ordinal = (n: number) => {
  if (n % 100 >= 11 && n % 100 <= 13) return `${n}th`;
  return `${n}${({ 1: 'st', 2: 'nd', 3: 'rd' } as Record<number, string>)[n % 10] ?? 'th'}`;
};

/** What usually goes out or comes in by now, one tap away from the queue. */
function DueNow({ data, onAnswered }: { data: PhoneQueue; onAnswered: (d: PhoneQueue) => void }) {
  const answer = useMutation({
    mutationFn: ({ profile, key, add }: { profile: string; key: string; add: boolean }) => api.queueDue(profile, key, add),
    onSuccess: onAnswered,
  });
  const several = data.profiles.length > 1;
  return (
    <Card className="gap-0 py-0">
      <div className="flex items-center gap-2 px-4 pt-4 pb-2 text-sm font-semibold">
        <CalendarClock className="size-4 text-muted-foreground" /> Due now
        <span className="font-normal text-muted-foreground">· the usual, not in yet</span>
      </div>
      <div className="divide-y">
        {data.due.map((d) => {
          const busy = answer.isPending && answer.variables?.key === d.key && answer.variables.profile === d.profile;
          return (
            <div key={`${d.profile}|${d.key}`} className="flex items-center gap-3 px-4 py-3">
              <div className="min-w-0 flex-1">
                <div className="truncate font-medium">{d.description}</div>
                <div className="truncate text-xs text-muted-foreground">
                  {ordinal(d.day)} · {d.category}{several ? ` · ${d.profile}` : ''}
                </div>
              </div>
              <span className="tabular-nums">
                {d.transaction_type === 'Income' ? '+' : ''}{fmtMoneyExact(d.amount, data.profiles.find((p) => p.name === d.profile)?.currency)}
              </span>
              <Button variant="ghost" size="icon" disabled={busy} aria-label={`Not this month: ${d.description}`} title="Not this month"
                onClick={() => answer.mutate({ profile: d.profile, key: d.key, add: false })}><X className="size-4" /></Button>
              <Button size="sm" disabled={busy} aria-label={`Add ${d.description}`}
                onClick={() => answer.mutate({ profile: d.profile, key: d.key, add: true })}><Plus className="size-4" /> Add</Button>
            </div>
          );
        })}
      </div>
      {answer.isError && <p className="px-4 pb-3 text-sm text-destructive">{(answer.error as Error).message}</p>}
    </Card>
  );
}

function AddForm({ data, onAdded }: { data: PhoneQueue; onAdded: (d: PhoneQueue) => void }) {
  const users = useQuery({ queryKey: ['users'], queryFn: () => api.listUsers() });
  const active = users.data?.find((u) => u.is_active)?.username;
  const [chosen, setChosen] = useState('');
  const [type, setType] = useState<'Expense' | 'Income'>('Expense');
  const [category, setCategory] = useState('');
  const [account, setAccount] = useState('');
  const [date, setDate] = useState(todayValue);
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
              <Choice id="q-account" label="Bank account" value={profile.accounts.includes(account) ? account : ''} onChange={setAccount} options={profile.accounts} placeholder="The usual one" />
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
