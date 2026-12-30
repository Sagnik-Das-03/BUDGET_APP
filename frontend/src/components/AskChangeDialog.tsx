import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '../lib/api';
import type { ChangeFields, Transaction } from '../lib/types';
import { useConfirmDialog } from '../lib/useConfirmDialog';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';

/** On the phone: asks the desktop to change or delete a transaction
 *  (backend/app/phone_link/changes.py). Nothing changes here until the desktop
 *  says yes and the phone refreshes. Not for splits or transfers. */
export function AskChangeDialog({ txn, profile, onClose }: { txn: Transaction | null; profile: string; onClose: () => void }) {
  return (
    <Dialog open={!!txn} onOpenChange={(open) => { if (!open) onClose(); }}>
      {txn && <AskChange key={txn.transaction_id} txn={txn} profile={profile} onClose={onClose} />}
    </Dialog>
  );
}

function AskChange({ txn, profile, onClose }: { txn: Transaction; profile: string; onClose: () => void }) {
  const qc = useQueryClient();
  const queue = useQuery({ queryKey: ['phoneQueue'], queryFn: api.phoneQueue, retry: false });
  const { confirm, dialog } = useConfirmDialog();
  const [draft, setDraft] = useState({ date: txn.date, description: txn.description, amount: String(txn.amount), category: txn.category });
  const ask = useMutation({
    mutationFn: (after: ChangeFields | null) => api.queueChange(profile, txn.transaction_id, after),
    onSuccess: (data) => { qc.setQueryData(['phoneQueue'], data); onClose(); },
  });
  const categories = queue.data?.profiles.find((p) => p.name === profile)?.categories
    .filter((c) => c.is_income === (txn.transaction_type === 'Income')).map((c) => c.name) ?? [];
  const options = [...new Set([txn.category, ...categories])];
  const amount = Number(draft.amount);
  const after: ChangeFields = { date: draft.date, description: draft.description.trim(), amount, category: draft.category };
  const changed = after.date !== txn.date || after.description !== txn.description || amount !== txn.amount || after.category !== txn.category;
  const valid = !!after.date && !!after.description && amount > 0 && Number.isFinite(amount);

  return (
    <DialogContent className="sm:max-w-md">
      <DialogHeader>
        <DialogTitle>Change {txn.description}</DialogTitle>
        <DialogDescription>Goes to the desktop, which asks you before changing it. It shows here after the next refresh.</DialogDescription>
      </DialogHeader>
      <div className="grid gap-3">
        <div className="grid gap-1.5"><Label htmlFor="ask-date">Date</Label>
          <Input id="ask-date" type="date" value={draft.date} onChange={(e) => setDraft({ ...draft, date: e.target.value })} /></div>
        <div className="grid gap-1.5"><Label htmlFor="ask-description">Description</Label>
          <Input id="ask-description" value={draft.description} maxLength={255} onChange={(e) => setDraft({ ...draft, description: e.target.value })} /></div>
        <div className="grid gap-1.5"><Label htmlFor="ask-amount">Amount</Label>
          <Input id="ask-amount" type="number" inputMode="decimal" step="0.01" value={draft.amount} onChange={(e) => setDraft({ ...draft, amount: e.target.value })} /></div>
        <div className="grid gap-1.5"><Label htmlFor="ask-category">Category</Label>
          <Select value={draft.category} onValueChange={(v) => setDraft({ ...draft, category: v })}>
            <SelectTrigger id="ask-category"><SelectValue /></SelectTrigger>
            <SelectContent>{options.map((c) => <SelectItem key={c} value={c}>{c}</SelectItem>)}</SelectContent>
          </Select></div>
        {ask.isError && <p className="text-sm text-destructive">{(ask.error as Error).message}</p>}
      </div>
      <DialogFooter className="gap-2 sm:justify-between">
        <Button variant="destructive" disabled={ask.isPending}
          onClick={async () => { if (await confirm(`Ask the desktop to delete ${txn.description}?`, { confirmLabel: 'Ask to delete' })) ask.mutate(null); }}>
          Delete
        </Button>
        <Button disabled={!changed || !valid || ask.isPending} onClick={() => ask.mutate(after)}>
          {ask.isPending ? 'Sending…' : 'Ask the desktop'}
        </Button>
      </DialogFooter>
      {dialog}
    </DialogContent>
  );
}
