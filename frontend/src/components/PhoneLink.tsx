import { useEffect, useRef, useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { QrCode, Search, Smartphone } from 'lucide-react';
import { api } from '../lib/api';
import { CodeField } from '@/components/TwoStep';
import { codeNeeded } from '@/lib/twoStep';
import type { LinkedPhone, NearbyPhone, PhoneInbox } from '../lib/types';
import { useConfirmDialog } from '../lib/useConfirmDialog';
import { PhoneRadar } from './PhoneRadar';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Dialog, DialogContent, DialogDescription, DialogTitle } from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';

// Linking the phone to this computer and putting the logged-in account on it:
// on the Account page. The Phone queue page shows only PhoneConnection.

const LOOKS = 12; // about 20 seconds
const pause = (ms: number) => new Promise((done) => setTimeout(done, ms));

const PROBLEM: Record<string, string> = {
  'not found': 'Not found yet. In the Budget Tracker app on the phone, start the server and tap "Look" under Devices, Desktop. Both have to be on the same Wi-Fi.',
  refused: 'The phone is there, but refused. Tap "Look" in its app. If it was unlinked there, unlink it here too and link it again.',
  failed: 'Something went wrong while collecting. Trying again.',
};

const MAX_PHONES = 10;

/** Each linked phone with its account buttons, and how to link one (more). */
export function PhoneLinkCard({ data }: { data: PhoneInbox }) {
  // After an unlink: the phone didn't hear it, or other accounts keep it.
  const [notice, setNotice] = useState<React.ReactNode>(null);
  return (
    <>
      {notice && (
        <Card className="border-amber-500/50">
          <CardContent className="text-sm">{notice}</CardContent>
        </Card>
      )}
      {data.phones.length > 0 && <LinkedPhones data={data} onNotice={setNotice} />}
      {data.phones.length < MAX_PHONES && <LinkPhone data={data} another={data.phones.length > 0} />}
    </>
  );
}

function news(data: PhoneInbox, phone: LinkedPhone) {
  return phone.nearby ? 'Connected. What you send from it shows up here.'
    : data.looking ? PROBLEM[phone.error] ?? 'Looking for it…'
    : 'Not looking. Press Look for phone here and on the phone when you want to send something.';
}

/** The queue's view of the links: is each phone there, and look for them. */
export function PhoneConnection({ data }: { data: PhoneInbox }) {
  const search = useInboxAction(api.phoneSearch);
  const stop = useInboxAction(api.phoneStop);
  return (
    <Card>
      <CardContent className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center gap-4">
          <PhoneRadar icon={Smartphone} looking={data.looking} found={data.nearby} />
          <div className="min-w-0 flex-1 basis-60">
            <div className="font-semibold">{data.phones.length === 1 ? data.phone : `${data.phones.length} phones`}</div>
            {data.phones.length === 1 && <p className="text-sm text-muted-foreground">{news(data, data.phones[0])}</p>}
            {search.error && <p className="text-sm text-destructive">{(search.error as Error).message}</p>}
          </div>
          <LookButton data={data} search={search} stop={stop} />
        </div>
        {data.phones.length > 1 && data.phones.map((p) => (
          <div key={p.id} className="flex items-baseline gap-2 border-t pt-2 text-sm">
            <span className="font-medium">{p.name}</span>
            <span className="text-muted-foreground">{news(data, p)}</span>
          </div>
        ))}
      </CardContent>
    </Card>
  );
}

function LookButton({ data, search, stop }: { data: PhoneInbox; search: InboxAction; stop: InboxAction }) {
  return data.looking
    ? <Button variant="outline" onClick={() => stop.mutate()}>Stop</Button>
    : <Button disabled={search.isPending} onClick={() => search.mutate()}><Search className="size-4" /> Look for phone</Button>;
}

type InboxAction = ReturnType<typeof useInboxAction<void>>;

function useInboxAction<V = void>(action: (v: V) => Promise<PhoneInbox>) {
  const queryClient = useQueryClient();
  return useMutation({ mutationFn: action, onSuccess: (d) => queryClient.setQueryData(['phoneInbox'], d) });
}

function LinkedPhones({ data, onNotice }: { data: PhoneInbox; onNotice: (notice: React.ReactNode) => void }) {
  const search = useInboxAction(api.phoneSearch);
  const stop = useInboxAction(api.phoneStop);
  const unlink = useInboxAction(api.phoneUnlink);
  const addMine = useInboxAction(api.phoneAddMyAccount);
  const removeMine = useInboxAction(api.phoneRemoveMyAccount);
  const { confirm, dialog } = useConfirmDialog();
  const error = search.error ?? unlink.error ?? addMine.error ?? removeMine.error;
  const busy = unlink.isPending || addMine.isPending || removeMine.isPending;

  async function askRemoveMine(phone: LinkedPhone) {
    const yes = await confirm('Your profiles and their keys leave the phone the next time it connects. Other accounts on it stay.', {
      title: `Take your account off ${phone.name}?`, confirmLabel: 'Take it off',
    });
    if (yes) removeMine.mutate(phone.id);
  }

  async function askUnlink(phone: LinkedPhone) {
    const yes = await confirm(
      "It can't send anything here until you link it again. What already arrived stays. If other accounts are on it, only yours comes off. If the phone can't be reached now, unlink it in its app too.",
      { title: `Unlink ${phone.name}?`, confirmLabel: 'Unlink' },
    );
    if (!yes) return;
    // Awaited, not a mutate callback: this row is gone as soon as the phone is.
    const d = await unlink.mutateAsync(phone.id).catch(() => null);
    if (!d) return;
    if (d.phones.some((p) => p.id === phone.id)) {
      onNotice(<><b>Your account is off {phone.name}.</b> Other accounts still use it, so it stays linked for them.</>);
    } else if (d.phone_told === false) {
      onNotice(<><b>{phone.name} wasn't reached.</b> It still shows its profiles and keeps their reader keys until you tap
        <b> Unlink</b> in its Budget Tracker app.</>);
    } else onNotice(null);
  }

  return (
    <Card>
      <CardContent className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center gap-4">
          <PhoneRadar icon={Smartphone} looking={data.looking} found={data.nearby} />
          <div className="min-w-0 flex-1 basis-60">
            <div className="font-semibold">{data.phones.length === 1 ? 'Linked phone' : `${data.phones.length} linked phones`}</div>
            <p className="text-sm text-muted-foreground">Each phone shows the accounts that added themselves to it.</p>
          </div>
          <LookButton data={data} search={search} stop={stop} />
        </div>
        {data.phones.map((phone) => (
          <div key={phone.id} className="flex flex-wrap items-center gap-x-4 gap-y-2 border-t pt-3">
            <div className="min-w-0 flex-1 basis-60">
              <div className="font-medium">{phone.name}</div>
              <p className="text-sm text-muted-foreground">{news(data, phone)}</p>
              {phone.on_phone ? (
                <p className="text-sm text-muted-foreground">
                  Your account is on it.{' '}
                  {phone.not_on_phone.length > 0 && (
                    <span className="text-foreground">
                      {phone.not_on_phone.length === 1 ? '1 new profile isn\'t' : `${phone.not_on_phone.length} new profiles aren't`} on
                      it yet ({phone.not_on_phone.join(', ')}): connect the phone to send {phone.not_on_phone.length === 1 ? 'it' : 'them'}.
                    </span>
                  )}
                </p>
              ) : (
                <p className="text-sm text-muted-foreground">Your account isn't on it: it shows none of your profiles.</p>
              )}
            </div>
            {phone.on_phone
              ? <Button variant="ghost" disabled={busy} onClick={() => askRemoveMine(phone)}>Take my account off</Button>
              : <Button variant="outline" disabled={busy} onClick={() => addMine.mutate(phone.id)}>Add my account</Button>}
            <Button variant="ghost" className="text-destructive" disabled={busy} onClick={() => askUnlink(phone)}>Unlink</Button>
          </div>
        ))}
        {error && <p className="text-sm text-destructive">{(error as Error).message}</p>}
      </CardContent>
      {dialog}
    </Card>
  );
}

function LinkPhone({ data, another }: { data: PhoneInbox; another: boolean }) {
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

  // Two-step login on: linking asks for a code first (a linked phone sees every profile).
  const [codeFor, setCodeFor] = useState<string | null>(null);
  const [linkCode, setLinkCode] = useState('');
  const start = useMutation({
    mutationFn: api.phoneLinkStart,
    onSuccess: (d) => { setCodeFor(null); setLinkCode(''); queryClient.setQueryData(['phoneInbox'], d); },
    onError: (e: Error, sent) => {
      if (codeNeeded(e)) { setCodeFor(sent.address); setMessage(''); return; }
      setMessage(e.message);
      if (!sent.code) setPhones([]);
    },
  });

  return (
    <Card>
      <CardContent className="flex flex-col gap-4">
        <div className="flex flex-wrap items-center gap-4">
          <PhoneRadar icon={Smartphone} looking={looking} found={false} />
          <div className="min-w-0 flex-1 basis-60">
            <div className="font-semibold">{another ? 'Link another phone' : 'Link your phone'}</div>
            <p className="text-sm text-muted-foreground">
              Scan a QR code with the phone: works on any Wi-Fi, or none. Or, on a Wi-Fi where they can see each other, start the
              server in the phone app, tap "Find on this Wi-Fi" and look for it here. You only do this once per phone.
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
                key={p.address} type="button" disabled={start.isPending} onClick={() => start.mutate({ address: p.address })}
                className="flex w-36 flex-col items-center gap-2 rounded-lg border p-4 text-center transition-colors hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
              >
                <span className="flex size-12 items-center justify-center rounded-full bg-primary text-primary-foreground"><Smartphone className="size-6" /></span>
                <span className="w-full truncate text-sm font-medium">{p.name}</span>
                <span className="text-xs text-muted-foreground">{p.address}</span>
              </button>
            ))}
          </div>
        )}
        {codeFor && (
          <div className="flex flex-wrap items-end gap-2">
            <CodeField id="link-two-step-code" value={linkCode} onChange={setLinkCode}
              onEnter={() => start.mutate({ address: codeFor, code: linkCode })} />
            <Button disabled={!linkCode.trim() || start.isPending} onClick={() => start.mutate({ address: codeFor, code: linkCode })}>Link</Button>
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
  const [needCode, setNeedCode] = useState(false); // two-step login on
  const [twoStepCode, setTwoStepCode] = useState('');

  async function show() {
    try {
      const made = await api.phoneLinkQr(needCode ? twoStepCode : undefined);
      setNeedCode(false);
      const QR = await import('qrcode');
      const svg = await QR.toString(made.text, { type: 'svg', margin: 2, errorCorrectionLevel: 'M' });
      setShown({ code: made.code, svg, until: Date.now() + made.seconds * 1000 });
    } catch (e) {
      if (codeNeeded(e)) setNeedCode(true);
      else setError((e as Error).message);
    }
  }
  // The first code, asked for once it's open (set when it comes, never at once).
  useEffect(() => { Promise.resolve().then(show); }, []); // eslint-disable-line react-hooks/exhaustive-deps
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
            : <span className="text-center text-sm text-neutral-600">
              {expired ? 'This code has expired.' : needCode ? 'Your two-step code first.' : 'Making a code…'}
            </span>}
        </div>
        {needCode && (
          <div className="flex items-end gap-2">
            <CodeField id="qr-two-step-code" value={twoStepCode} onChange={setTwoStepCode} onEnter={show} />
            <Button disabled={!twoStepCode.trim()} onClick={() => { setError(''); show(); }}>Show</Button>
          </div>
        )}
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
            ? <Button onClick={() => { setError(''); show(); }}>New code</Button>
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
        if (!d.linking) { // linked: the pairing is over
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

