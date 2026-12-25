import { useEffect, useRef, useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Check, FileUp, QrCode, Search, Smartphone, X } from 'lucide-react';
import { api } from '../lib/api';
import { fmtMoneyExact } from '../lib/format';
import type { NearbyPhone, PhoneInbox } from '../lib/types';
import { useConfirmDialog } from '../lib/useConfirmDialog';
import { useDecide, usePhoneInbox } from '../lib/usePhoneInbox';
import { PhoneRadar } from '../components/PhoneRadar';
import { PossibleDuplicate } from '../components/PossibleDuplicate';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Dialog, DialogContent, DialogDescription, DialogTitle } from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';

const LOOKS = 12; // about 20 seconds
const pause = (ms: number) => new Promise((done) => setTimeout(done, ms));

const PROBLEM: Record<string, string> = {
  'not found': 'Not found yet. In the Budget Tracker app on the phone, start the server and tap "Look for desktop". Both have to be on the same Wi-Fi.',
  refused: 'The phone is there, but refused. Tap "Look for desktop" in its app. If it was unlinked there, unlink it here too and link it again.',
  failed: 'Something went wrong while collecting. Trying again.',
};

export function Phone() {
  const inbox = usePhoneInbox();
  const data = inbox.data;
  return (
    <div className="flex flex-col gap-4">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Phone</h1>
        <p className="text-sm text-muted-foreground">Transactions you queued on your phone, added here once you accept them.</p>
      </div>
      {inbox.isError && <Card><CardContent className="text-sm text-destructive">{(inbox.error as Error).message}</CardContent></Card>}
      {data && (data.phone ? <Linked data={data} /> : <LinkPhone data={data} />)}
      {data?.phone && <FromAFile />}
      {data && (data.phone || data.items.length > 0) && <Waiting data={data} />}
    </div>
  );
}

function useInboxAction(action: () => Promise<PhoneInbox>) {
  const queryClient = useQueryClient();
  return useMutation({ mutationFn: action, onSuccess: (d) => queryClient.setQueryData(['phoneInbox'], d) });
}

function Linked({ data }: { data: PhoneInbox }) {
  const search = useInboxAction(api.phoneSearch);
  const stop = useInboxAction(api.phoneStop);
  const unlink = useInboxAction(api.phoneUnlink);
  const addMine = useInboxAction(api.phoneAddMyAccount);
  const removeMine = useInboxAction(api.phoneRemoveMyAccount);
  const { confirm, dialog } = useConfirmDialog();
  const error = search.error ?? unlink.error ?? addMine.error ?? removeMine.error;

  async function askRemoveMine() {
    const yes = await confirm('Your profiles and their keys leave the phone the next time it connects. Other accounts on it stay.', {
      title: `Take your account off ${data.phone}?`, confirmLabel: 'Take it off',
    });
    if (yes) removeMine.mutate();
  }

  async function askUnlink() {
    const yes = await confirm("It can't send anything here until you link it again. What already arrived stays.", {
      title: `Unlink ${data.phone}?`, confirmLabel: 'Unlink',
    });
    if (yes) unlink.mutate();
  }

  return (
    <Card>
      <CardContent className="flex flex-wrap items-center gap-4">
        <PhoneRadar icon={Smartphone} looking={data.looking} found={data.nearby} />
        <div className="min-w-0 flex-1 basis-60">
          <div className="font-semibold">{data.phone}</div>
          <p className="text-sm text-muted-foreground">
            {data.nearby ? 'Connected. What you send from the phone shows up here.'
              : data.looking ? PROBLEM[data.error] ?? 'Looking for it…'
              : 'Not looking. Press the button here and on the phone when you want to send something.'}
          </p>
          {data.on_phone ? (
            <p className="text-sm text-muted-foreground">
              Your account is on this phone.{' '}
              {data.not_on_phone.length > 0 && (
                <span className="text-foreground">
                  {data.not_on_phone.length === 1 ? '1 new profile isn\'t' : `${data.not_on_phone.length} new profiles aren't`} on
                  it yet ({data.not_on_phone.join(', ')}): connect the phone to send {data.not_on_phone.length === 1 ? 'it' : 'them'}.
                </span>
              )}
            </p>
          ) : (
            <p className="text-sm text-muted-foreground">Your account isn't on this phone: it shows none of your profiles.</p>
          )}
          {error && <p className="text-sm text-destructive">{(error as Error).message}</p>}
        </div>
        {data.looking
          ? <Button variant="outline" onClick={() => stop.mutate()}>Stop</Button>
          : <Button disabled={search.isPending} onClick={() => search.mutate()}><Search className="size-4" /> Look for phone</Button>}
        {data.on_phone
          ? <Button variant="ghost" disabled={removeMine.isPending} onClick={askRemoveMine}>Take my account off</Button>
          : <Button variant="outline" disabled={addMine.isPending} onClick={() => addMine.mutate()}>Add my account to this phone</Button>}
        <Button variant="ghost" className="text-destructive" disabled={unlink.isPending} onClick={askUnlink}>Unlink</Button>
      </CardContent>
      {dialog}
    </Card>
  );
}

/** For a Wi-Fi that keeps devices apart: the queue, sent by WhatsApp, mail or Bluetooth. */
function FromAFile() {
  const queryClient = useQueryClient();
  const input = useRef<HTMLInputElement>(null);
  const read = useMutation({
    mutationFn: api.phoneImportFile,
    onSuccess: (d) => queryClient.setQueryData(['phoneInbox'], d.inbox),
    onSettled: () => { if (input.current) input.current.value = ''; },
  });
  const r = read.data;
  return (
    <Card>
      <CardContent className="flex flex-wrap items-center gap-3">
        <div className="min-w-0 flex-1 basis-60">
          <div className="font-semibold">Import a file from the phone</div>
          <p className="text-sm text-muted-foreground">
            When the Wi-Fi keeps them apart: tap "Send as a file" on the phone's Queue page, send it to yourself, and choose it here. It's locked: only this computer can open it.
          </p>
          {r && (
            <p className="text-sm">
              {r.new ? `${r.new} new, waiting for your answer below.` : 'Nothing new in that file.'}
              {r.already > 0 && ` ${r.already} had already arrived.`}
            </p>
          )}
          {read.isError && <p className="text-sm text-destructive">{(read.error as Error).message}</p>}
        </div>
        <input ref={input} type="file" accept=".btq" className="hidden" aria-label="Queue file from the phone"
          onChange={(e) => { const f = e.target.files?.[0]; if (f) read.mutate(f); }} />
        <Button variant="outline" disabled={read.isPending} onClick={() => input.current?.click()}><FileUp className="size-4" /> Choose file</Button>
      </CardContent>
    </Card>
  );
}

function LinkPhone({ data }: { data: PhoneInbox }) {
  const queryClient = useQueryClient();
  const [looking, setLooking] = useState(false);
  const [phones, setPhones] = useState<NearbyPhone[]>([]);
  const [address, setAddress] = useState('');
  const [byAddress, setByAddress] = useState(false);
  const [message, setMessage] = useState('');
  const [qr, setQr] = useState(false);
  const run = useRef(0); // only the latest search counts; leaving the page ends it
  useEffect(() => () => { run.current++; }, []);

  async function look() {
    const mine = ++run.current;
    setLooking(true);
    setPhones([]);
    setMessage('');
    try {
      let found: NearbyPhone[] = [];
      for (let i = 0; i < LOOKS && !found.length; i++) {
        if (i) await pause(900);
        if (run.current !== mine) return;
        found = await api.phoneLook(byAddress ? address : '');
        if (run.current !== mine) return;
      }
      setPhones(found);
      if (!found.length) setMessage('No phone found. Check that it\'s on the same Wi-Fi and its app says "Visible", or enter its address.');
    } catch (e) {
      if (run.current !== mine) return;
      setMessage((e as Error).message);
    }
    setLooking(false);
  }

  const start = useMutation({
    mutationFn: api.phoneLinkStart,
    onSuccess: (d) => queryClient.setQueryData(['phoneInbox'], d),
    onError: (e: Error) => { setMessage(e.message); setPhones([]); },
  });

  return (
    <Card>
      <CardContent className="flex flex-col gap-4">
        <div className="flex flex-wrap items-center gap-4">
          <PhoneRadar icon={Smartphone} looking={looking} found={false} />
          <div className="min-w-0 flex-1 basis-60">
            <div className="font-semibold">Link your phone</div>
            <p className="text-sm text-muted-foreground">
              Scan a QR code with the phone: works on any Wi-Fi, or none. Or, on a Wi-Fi where they can see each other, start the
              server in the phone app, tap "Link a desktop" and look for it here. You only do this once.
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <Button onClick={() => setQr(true)}><QrCode className="size-4" /> Link with a QR code</Button>
            {looking
              ? <Button variant="outline" onClick={() => { run.current++; setLooking(false); }}>Stop</Button>
              : <Button variant="outline" disabled={byAddress && !address.trim()} onClick={look}><Search className="size-4" /> Look for phone</Button>}
          </div>
        </div>
        {phones.length > 0 && (
          <div className="flex flex-wrap gap-3">
            {phones.map((p) => (
              <button
                key={p.address} type="button" disabled={start.isPending} onClick={() => start.mutate(p.address)}
                className="flex w-36 flex-col items-center gap-2 rounded-lg border p-4 text-center transition-colors hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
              >
                <span className="flex size-12 items-center justify-center rounded-full bg-primary text-primary-foreground"><Smartphone className="size-6" /></span>
                <span className="w-full truncate text-sm font-medium">{p.name}</span>
                <span className="text-xs text-muted-foreground">{p.address}</span>
              </button>
            ))}
          </div>
        )}
        {message && <p className="text-sm text-destructive">{message}</p>}
        {byAddress ? (
          <div className="flex flex-wrap items-center gap-2">
            <Input className="w-44" placeholder="192.168.0.12" aria-label="The phone's address" value={address} onChange={(e) => setAddress(e.target.value)} />
            <span className="text-xs text-muted-foreground">The numbers after http:// in the phone app, without :8000</span>
          </div>
        ) : (
          <Button variant="link" size="sm" className="self-start px-0" onClick={() => setByAddress(true)}>Can't find it? Enter its address</Button>
        )}
      </CardContent>
      {data.linking && <CompareNumbers linking={data.linking} onEnd={(m) => { setPhones([]); setMessage(m); }} />}
      {qr && <QrLink onEnd={(m) => { setQr(false); setMessage(m); }} />}
    </Card>
  );
}

/** The desktop shows a secret, the phone scans it: no network needed. */
function QrLink({ onEnd }: { onEnd: (message: string) => void }) {
  const queryClient = useQueryClient();
  const [shown, setShown] = useState<{ code: string; svg: string; until: number } | null>(null);
  const [left, setLeft] = useState(0);
  const [error, setError] = useState('');

  async function show() {
    setError('');
    try {
      const made = await api.phoneLinkQr();
      const QR = await import('qrcode');
      const svg = await QR.toString(made.text, { type: 'svg', margin: 2, errorCorrectionLevel: 'M' });
      setShown({ code: made.code, svg, until: Date.now() + made.seconds * 1000 });
    } catch (e) {
      setError((e as Error).message);
    }
  }
  useEffect(() => { show(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!shown) return;
    const tick = () => setLeft(Math.max(0, Math.round((shown.until - Date.now()) / 1000)));
    tick();
    const timer = setInterval(tick, 1000);
    return () => clearInterval(timer);
  }, [shown]);

  const confirm = useMutation({
    mutationFn: () => api.phoneLinkQrConfirm(shown!.code),
    onSuccess: (d) => { queryClient.setQueryData(['phoneInbox'], d); onEnd(''); },
    onError: (e: Error) => setError(e.message),
  });

  async function cancel() {
    queryClient.setQueryData(['phoneInbox'], await api.phoneLinkCancel());
    onEnd('');
  }

  const expired = shown !== null && left === 0;
  return (
    <Dialog open>
      <DialogContent className="sm:max-w-sm" showCloseButton={false}>
        <DialogTitle className="text-center">Scan this with the phone</DialogTitle>
        <DialogDescription className="text-center">
          In the Budget Tracker app on the phone, tap "Scan QR code" under Desktop.
        </DialogDescription>
        {/* Dark on white whatever the theme: that's what scanners read best. */}
        <div className="mx-auto flex size-60 items-center justify-center rounded-lg bg-white p-2">
          {shown && !expired
            ? <div className="size-full [&>svg]:size-full" role="img" aria-label="QR code to link the phone" dangerouslySetInnerHTML={{ __html: shown.svg }} />
            : <span className="text-center text-sm text-neutral-600">{expired ? 'This code has expired.' : 'Making a code…'}</span>}
        </div>
        {shown && !expired && (
          <>
            <div className="text-center font-mono text-3xl font-semibold tracking-widest">{shown.code.slice(0, 3)} {shown.code.slice(3)}</div>
            <p className="text-center text-sm text-muted-foreground">
              Press Linked when the phone shows this number. Only for {Math.floor(left / 60)}:{String(left % 60).padStart(2, '0')} more: anyone who sees the code could link instead.
            </p>
          </>
        )}
        {error && <p className="text-center text-sm text-destructive">{error}</p>}
        <div className="grid grid-cols-2 gap-2">
          <Button variant="outline" onClick={cancel}>Cancel</Button>
          {expired
            ? <Button onClick={show}>New code</Button>
            : <Button disabled={!shown || confirm.isPending} onClick={() => confirm.mutate()}>Linked</Button>}
        </div>
      </DialogContent>
    </Dialog>
  );
}

function CompareNumbers({ linking, onEnd }: { linking: { name: string; code: string }; onEnd: (message: string) => void }) {
  const queryClient = useQueryClient();
  const [waiting, setWaiting] = useState(false);
  const live = useRef(true);
  useEffect(() => {
    live.current = true;
    return () => { live.current = false; };
  }, []);

  // Asks again until the phone has said yes as well.
  async function same() {
    setWaiting(true);
    try {
      while (live.current) {
        const d = await api.phoneLinkConfirm();
        if (d.phone) {
          onEnd('');
          queryClient.setQueryData(['phoneInbox'], d);
          return;
        }
        await pause(1500);
      }
    } catch (e) {
      if (!live.current) return;
      onEnd((e as Error).message);
      queryClient.invalidateQueries({ queryKey: ['phoneInbox'] });
    }
  }

  async function cancel() {
    live.current = false;
    queryClient.setQueryData(['phoneInbox'], await api.phoneLinkCancel());
    onEnd('');
  }

  return (
    <Dialog open>
      <DialogContent className="sm:max-w-sm" showCloseButton={false}>
        <DialogTitle className="text-center">Link {linking.name}?</DialogTitle>
        <div className="py-2 text-center font-mono text-4xl font-semibold tracking-widest">{linking.code.slice(0, 3)} {linking.code.slice(3)}</div>
        <DialogDescription className="text-center">
          {waiting ? 'Now tap "Same number" on the phone.'
            : "Does the phone show the same number? If it doesn't, cancel: someone else on the Wi-Fi may be trying to link."}
        </DialogDescription>
        <div className="grid grid-cols-2 gap-2">
          <Button variant="outline" onClick={cancel}>Cancel</Button>
          <Button disabled={waiting} onClick={same}>{waiting ? 'Waiting…' : 'Same number'}</Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}

function Waiting({ data }: { data: PhoneInbox }) {
  const [categories, setCategories] = useState<Record<string, string>>({});
  const decide = useDecide();
  const answer = (ids: string[], add: boolean) => decide.mutate(ids.map((id) => ({ id, add, category: categories[id] })));
  const addable = data.items.filter((i) => i.profile_exists).map((i) => i.id);
  const problems = decide.data?.problems ?? [];

  return (
    <Card className="gap-0 py-0">
      <div className="flex flex-wrap items-center gap-2 px-6 py-4">
        <div className="flex-1 text-sm font-semibold">
          {data.items.length ? `${data.items.length} waiting for your answer` : 'Nothing is waiting'}
        </div>
        {data.items.length > 1 && (
          <>
            <Button size="sm" variant="outline" disabled={decide.isPending} onClick={() => answer(data.items.map((i) => i.id), false)}>Decline all</Button>
            <Button size="sm" disabled={decide.isPending || !addable.length} onClick={() => answer(addable, true)}>Accept all</Button>
          </>
        )}
      </div>
      {decide.isError && <p className="px-6 pb-3 text-sm text-destructive">{(decide.error as Error).message}</p>}
      {problems.map((p, n) => <p key={n} className="px-6 pb-3 text-sm text-destructive">{p}</p>)}
      {data.items.length > 0 && (
        <Table className="border-t">
          <TableHeader>
            <TableRow>
              <TableHead className="pl-6">Date</TableHead>
              <TableHead>Description</TableHead>
              <TableHead>Profile</TableHead>
              <TableHead>Category</TableHead>
              <TableHead className="text-right">Amount</TableHead>
              <TableHead className="pr-6"></TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {data.items.map((i) => {
              const options = [...new Set([i.category, ...(data.categories[i.profile] ?? [])])];
              return (
                <TableRow key={i.id}>
                  <TableCell className="pl-6 whitespace-nowrap">{i.date}</TableCell>
                  <TableCell>
                    {i.description}
                    {i.notes && <div className="text-xs text-muted-foreground">{i.notes}</div>}
                    <PossibleDuplicate item={i} />
                  </TableCell>
                  <TableCell>
                    <Badge variant="secondary">{i.profile}</Badge>
                    {!i.profile_exists && <div className="text-xs text-destructive">Not here any more</div>}
                  </TableCell>
                  <TableCell>
                    <Select value={categories[i.id] ?? i.category} onValueChange={(v) => setCategories({ ...categories, [i.id]: v })}>
                      <SelectTrigger size="sm" className="w-[150px]" aria-label={`Category of ${i.description}`}><SelectValue /></SelectTrigger>
                      <SelectContent>{options.map((c) => <SelectItem key={c} value={c}>{c}</SelectItem>)}</SelectContent>
                    </Select>
                  </TableCell>
                  <TableCell className="text-right whitespace-nowrap tabular-nums">
                    {i.transaction_type === 'Income' ? '+' : ''}{fmtMoneyExact(i.amount, i.currency)}
                  </TableCell>
                  <TableCell className="pr-6 text-right whitespace-nowrap">
                    <Button size="sm" variant="ghost" disabled={decide.isPending} onClick={() => answer([i.id], false)} aria-label={`Decline ${i.description}`} title="Decline"><X className="size-4" /></Button>
                    <Button size="sm" variant="ghost" disabled={decide.isPending || !i.profile_exists} onClick={() => answer([i.id], true)} aria-label={`Accept ${i.description}`} title="Accept"><Check className="size-4" /></Button>
                  </TableCell>
                </TableRow>
              );
            })}
          </TableBody>
        </Table>
      )}
    </Card>
  );
}
