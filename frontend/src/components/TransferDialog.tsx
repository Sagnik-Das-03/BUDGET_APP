import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '../lib/api';
import { useUndo } from '../lib/undoContext';
import { fmtMoneyExact } from '../lib/format';
import type { Transaction } from '../lib/types';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';

const CREATE = '__create__';

/** Mark one row as money moved to or from another profile of this account:
 *  pick the profile, then its matching row, or add the missing side there. */
export function TransferDialog({ txn, onClose }: { txn: Transaction | null; onClose: () => void }) {
  const qc = useQueryClient();
  const offerUndo = useUndo();
  const found = useQuery({
    queryKey: ['transfer-candidates', txn?.transaction_id],
    queryFn: () => api.transferCandidates(txn!.transaction_id),
    enabled: !!txn,
  });
  // What was picked by hand, for this transaction only; until then the
  // likeliest choice, ready to confirm.
  const [picked, setPicked] = useState<{ txn?: string; profile: string; pick: string | null }>({ profile: '', pick: null });
  const mine = picked.txn === txn?.transaction_id ? picked : { profile: '', pick: null };
  const profiles = found.data?.profiles ?? [];
  const profile = mine.profile || (profiles.find((p) => p.matches.length) ?? profiles[0])?.profile || '';
  const chosen = profiles.find((p) => p.profile === profile);
  const pick = mine.pick ?? (chosen ? chosen.matches[0]?.transaction_id ?? (chosen.same_currency ? CREATE : '') : '');
  const setProfile = (p: string) => setPicked({ txn: txn?.transaction_id, profile: p, pick: null });
  const setPick = (x: string) => setPicked({ txn: txn?.transaction_id, profile, pick: x });
  const why = chosen?.matches.find((m) => m.transaction_id === pick)?.why;

  const mark = useMutation({
    mutationFn: () => api.markTransfer({
      transaction_id: txn!.transaction_id, other_profile: profile,
      ...(pick === CREATE ? { create: true } : { other_transaction_id: pick }),
    }),
    onSuccess: () => {
      const id = txn!.transaction_id;
      offerUndo(`Marked as transfer with ${profile}`, () => api.unmarkTransfer(id).then(() => qc.invalidateQueries()));
      onClose();
      // Every total changes; the row's own candidates are gone, not stale.
      qc.removeQueries({ queryKey: ['transfer-candidates'] });
      qc.invalidateQueries({ predicate: (q) => q.queryKey[0] !== 'transfer-candidates' });
    },
  });

  const towards = txn?.transaction_type === 'Expense' ? 'to' : 'from';
  return (
    <Dialog open={!!txn} onOpenChange={(open) => { if (!open) onClose(); }}>
      <DialogContent className="sm:max-w-xl">
        <DialogHeader>
          <DialogTitle>Mark as transfer</DialogTitle>
          <DialogDescription>
            {txn && <>{txn.description}, {fmtMoneyExact(txn.amount)} on {txn.date}. </>}
            Money moved between your own profiles isn't income or spending: it shows as
            {txn?.transaction_type === 'Income' ? ' Moved in here and Moved out there.' : ' Moved out here and Moved in there.'}
          </DialogDescription>
        </DialogHeader>
        {found.isLoading ? <p className="text-sm text-muted-foreground">Looking…</p>
          : found.isError ? <p className="text-sm text-destructive">{(found.error as Error).message}</p>
          : !profiles.length ? <p className="text-sm">This account has no other profile to move money {towards}.</p>
          : (
            <div className="grid min-w-0 gap-3 text-sm">
              <label className="grid gap-1">
                <span className="text-muted-foreground">Moved {towards}</span>
                <Select value={profile} onValueChange={setProfile}>
                  <SelectTrigger><SelectValue /></SelectTrigger>
                  <SelectContent>
                    {profiles.map((p) => <SelectItem key={p.profile} value={p.profile}>{p.profile}</SelectItem>)}
                  </SelectContent>
                </Select>
              </label>
              {chosen && (
                <label className="grid min-w-0 gap-1">
                  <span className="text-muted-foreground">The same money in {chosen.profile}</span>
                  <Select value={pick} onValueChange={setPick}>
                    <SelectTrigger className="w-full min-w-0 *:data-[slot=select-value]:block *:data-[slot=select-value]:min-w-0 *:data-[slot=select-value]:truncate">
                      <SelectValue placeholder="Nothing to pair with" />
                    </SelectTrigger>
                    <SelectContent>
                      {chosen.matches.map((m) => (
                        <SelectItem key={m.transaction_id} value={m.transaction_id}>
                          {fmtMoneyExact(m.amount)} · {m.date} · {m.description}
                        </SelectItem>
                      ))}
                      {chosen.same_currency && <SelectItem value={CREATE}>Not there yet: add it to {chosen.profile}</SelectItem>}
                    </SelectContent>
                  </Select>
                  {!!why?.length && (
                    <span className="text-xs text-muted-foreground">Why this one: {why.join(' · ')}</span>
                  )}
                  {!chosen.same_currency && (
                    <span className="text-xs text-muted-foreground">
                      {chosen.profile} uses {chosen.currency}, so its side has to be added there first.
                    </span>
                  )}
                </label>
              )}
              {mark.isError && <p className="text-destructive">{(mark.error as Error).message}</p>}
            </div>
          )}
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>Cancel</Button>
          <Button disabled={!profile || !pick || mark.isPending} onClick={() => mark.mutate()}>
            {mark.isPending ? 'Marking…' : 'Mark as transfer'}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
