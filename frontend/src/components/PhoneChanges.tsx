import { Check, X } from 'lucide-react';
import { fmtMoneyExact } from '../lib/format';
import type { ChangeFields, PhoneInbox } from '../lib/types';
import { useConfirmDialog } from '../lib/useConfirmDialog';
import { CHANGE_LABELS as LABELS, changedFields } from '../lib/phoneChanges';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';

type Item = PhoneInbox['items'][number];

/** Edits and deletes asked for on the phone (backend/app/phone_link/changes.py).
 *  Each needs its own yes: no Accept all, and a delete asks once more. */
export function PhoneChanges({ items, busy, answer }: {
  items: Item[]; busy: boolean; answer: (ids: string[], add: boolean) => void;
}) {
  const { confirm, dialog } = useConfirmDialog();
  if (!items.length) return null;
  const show = (i: Item, k: keyof ChangeFields, v: ChangeFields) => (k === 'amount' ? fmtMoneyExact(v.amount, i.currency) : String(v[k]));

  const accept = async (i: Item) => {
    const c = i.change!;
    if (c.kind === 'delete' && !(await confirm(`Delete ${c.before.description} (${c.before.date}) from ${i.profile}? It goes to the Trash.`,
      { confirmLabel: 'Delete' }))) return;
    answer([i.id], true);
  };

  return (
    <div className="border-t">
      <div className="px-6 pt-4 pb-2 text-sm font-semibold">Changes asked for on the phone</div>
      <ul className="divide-y">
        {items.map((i) => {
          const c = i.change!;
          return (
            <li key={i.id} className="flex flex-wrap items-start gap-3 px-6 py-3">
              <div className="min-w-0 flex-1 text-sm">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge variant={c.kind === 'delete' ? 'destructive' : 'secondary'}>{c.kind === 'delete' ? 'Delete' : 'Edit'}</Badge>
                  <span className="font-medium">{c.before.description}</span>
                  <span className="text-muted-foreground">{c.before.date} · {fmtMoneyExact(c.before.amount, i.currency)}</span>
                  <Badge variant="secondary">{i.profile}</Badge>
                </div>
                {c.after && (
                  <ul className="mt-1 text-muted-foreground">
                    {changedFields(c.before, c.after).map((k) => (
                      <li key={k}>{LABELS[k]}: <s>{show(i, k, c.before)}</s> → <span className="text-foreground">{show(i, k, c.after!)}</span></li>
                    ))}
                  </ul>
                )}
                {i.now && (
                  <p className="mt-1 text-amber-700 dark:text-amber-400">
                    Changed here since the phone saw it. Here now:{' '}
                    {changedFields(c.before, i.now).map((k) => `${LABELS[k]} ${show(i, k, i.now!)}`).join(', ')}.
                    Accept puts the phone's version in its place.
                  </p>
                )}
                {i.problem && <p className="mt-1 text-destructive">{i.problem}</p>}
              </div>
              <div className="whitespace-nowrap">
                <Button size="sm" variant="ghost" disabled={busy} onClick={() => answer([i.id], false)}
                  aria-label={`Decline the change to ${c.before.description}`} title="Decline"><X className="size-4" /></Button>
                <Button size="sm" variant="ghost" disabled={busy || !i.profile_exists || !!i.problem} onClick={() => void accept(i)}
                  aria-label={`Accept the change to ${c.before.description}`} title="Accept"><Check className="size-4" /></Button>
              </div>
            </li>
          );
        })}
      </ul>
      {dialog}
    </div>
  );
}
