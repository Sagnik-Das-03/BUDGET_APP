import { useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { Smartphone } from 'lucide-react';
import { fmtMoneyExact } from '../lib/format';
import { useDecide, usePhoneInbox } from '../lib/usePhoneInbox';
import { Button } from '@/components/ui/button';
import { PossibleDuplicate } from './PossibleDuplicate';
import { Dialog, DialogContent, DialogDescription, DialogTitle } from '@/components/ui/dialog';

const SHOWN = 4;

/** Pops up on any page when the phone sends something. Closing it answers
 * nothing: the entries keep waiting on the Phone queue page. */
export function PhoneRequestDialog() {
  const inbox = usePhoneInbox();
  const navigate = useNavigate();
  const onPhonePage = useLocation().pathname === '/phone';
  const [seen, setSeen] = useState(() => new Set<string>());
  const [shownData, setShownData] = useState<typeof inbox.data>(undefined);
  const [open, setOpen] = useState(false);
  const decide = useDecide(() => setOpen(false));
  const data = inbox.data;
  // Possible duplicates first, so none hides under "and 3 more".
  const items = [...(data?.items ?? [])].sort((a, b) => Number(!!b.duplicate) - Number(!!a.duplicate));

  // Opens for a request not seen before, while rendering, not after.
  const [shownOnPhonePage, setShownOnPhonePage] = useState(onPhonePage);
  if (data !== shownData || onPhonePage !== shownOnPhonePage) {
    setShownData(data);
    setShownOnPhonePage(onPhonePage);
    const now = data?.items ?? [];
    const fresh = now.some((i) => !seen.has(i.id));
    if (fresh) setSeen(new Set([...seen, ...now.map((i) => i.id)]));
    if (now.length === 0 || onPhonePage) setOpen(false);
    else if (fresh) setOpen(true);
  }

  const profiles = [...new Set(items.map((i) => i.profile))];
  const answer = (add: boolean) => decide.mutate(items.map((i) => ({ id: i.id, add })));

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogContent className="sm:max-w-md" onOpenAutoFocus={(e) => e.preventDefault()}>
        <div className="flex flex-col items-center gap-3 text-center">
          <span className="flex size-14 items-center justify-center rounded-full bg-primary text-primary-foreground">
            <Smartphone className="size-7" />
          </span>
          <DialogTitle>{data?.phones.length === 1 ? data.phone : 'Your phone'}</DialogTitle>
          <DialogDescription>
            wants to add {items.length === 1 ? 'a transaction' : `${items.length} transactions`} to {profiles.join(', ')}
          </DialogDescription>
        </div>
        <ul className="divide-y rounded-md border text-sm">
          {items.slice(0, SHOWN).map((i) => (
            <li key={i.id} className="flex items-center gap-3 px-3 py-2">
              <div className="min-w-0 flex-1">
                <div className="truncate font-medium">{i.description}</div>
                <div className="truncate text-xs text-muted-foreground">{i.date} · {i.category} · {i.profile}</div>
                <PossibleDuplicate item={i} />
              </div>
              <span className="tabular-nums">{i.transaction_type === 'Income' ? '+' : ''}{fmtMoneyExact(i.amount, i.currency)}</span>
            </li>
          ))}
          {items.length > SHOWN && <li className="px-3 py-2 text-xs text-muted-foreground">and {items.length - SHOWN} more</li>}
        </ul>
        {decide.isError && <p className="text-sm text-destructive">{(decide.error as Error).message}</p>}
        <div className="grid grid-cols-3 gap-2">
          <Button variant="outline" disabled={decide.isPending} onClick={() => answer(false)}>Decline</Button>
          <Button variant="outline" disabled={decide.isPending} onClick={() => { setOpen(false); navigate('/phone'); }}>Review</Button>
          <Button disabled={decide.isPending} onClick={() => answer(true)}>Accept</Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}
