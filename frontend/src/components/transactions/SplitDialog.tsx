import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Plus, X } from 'lucide-react';
import { api } from '@/lib/api';
import { useUndo } from '@/lib/undoContext';
import { fmtMoneyExact } from '@/lib/format';
import { ANY } from '@/lib/transactionRows';
import type { Transaction } from '@/lib/types';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';

const MAX_PARTS = 10;
interface Part { category: string; amount: string }

const paise = (v: number) => Math.round(v * 100);

/** The first part takes whatever the others leave of the whole. */
function withRest(parts: Part[], whole: number): Part[] {
  const others = parts.slice(1).reduce((sum, p) => sum + paise(parseFloat(p.amount) || 0), 0);
  const rest = paise(whole) - others;
  return [{ ...parts[0], amount: rest > 0 ? (rest / 100).toFixed(2) : '' }, ...parts.slice(1)];
}

/** One row into parts with their own categories. The first part takes
 *  whatever the others leave, until you type its amount yourself. */
export function SplitDialog({ txn, onClose }: { txn: Transaction | null; onClose: () => void }) {
  const qc = useQueryClient();
  const offerUndo = useUndo();
  const categories = useQuery({ queryKey: ['categories'], queryFn: api.listCategories });
  const [parts, setParts] = useState<Part[]>([]);
  const [firstTyped, setFirstTyped] = useState(false);

  const [splitting, setSplitting] = useState<typeof txn>(null);
  if (txn && txn !== splitting) {  // a new one opened: start from it
    setSplitting(txn);
    setParts([{ category: txn.category, amount: String(txn.amount) }, { category: '', amount: '' }]);
    setFirstTyped(false);
  }

  function change(i: number, patch: Partial<Part>) {
    setParts((old) => {
      const next = old.map((p, j) => (j === i ? { ...p, ...patch } : p));
      return txn && !firstTyped && i > 0 && 'amount' in patch ? withRest(next, txn.amount) : next;
    });
    if (i === 0 && 'amount' in patch) setFirstTyped(true);
  }
  function remove(i: number) {
    setParts((old) => {
      const next = old.filter((_p, j) => j !== i);
      return txn && !firstTyped ? withRest(next, txn.amount) : next;
    });
  }

  const total = txn ? paise(txn.amount) : 0;
  const sum = parts.reduce((s, p) => s + paise(parseFloat(p.amount) || 0), 0);
  const left = total - sum;
  const ready = !!txn && parts.length >= 2 && left === 0
    && parts.every((p) => p.category && paise(parseFloat(p.amount) || 0) > 0);

  const split = useMutation({
    mutationFn: () => api.splitTransaction(txn!.transaction_id, parts.map((p) => ({ category: p.category, amount: parseFloat(p.amount) }))),
    onSuccess: () => {
      const { transaction_id: id, description } = txn!;
      qc.invalidateQueries();
      offerUndo(`Split "${description}" into ${parts.length} parts`, () => api.unsplitTransaction(id).then(() => qc.invalidateQueries()));
      onClose();
    },
  });

  const choices = (categories.data ?? []).filter((c) => !c.is_transfer);
  return (
    <Dialog open={!!txn} onOpenChange={(open) => { if (!open) { split.reset(); onClose(); } }}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>Split transaction</DialogTitle>
          <DialogDescription>
            {txn && <>{txn.description}, <strong>{fmtMoneyExact(txn.amount)}</strong> on {txn.date}. </>}
            Each part gets its own category. Together they add up to the whole amount, which is what the bank shows.
          </DialogDescription>
        </DialogHeader>
        <div className="flex flex-col gap-2">
          {parts.map((p, i) => (
            <div key={i} className="flex items-center gap-2">
              <Select value={p.category || ANY} onValueChange={(v) => change(i, { category: v === ANY ? '' : v })}>
                <SelectTrigger size="sm" className="min-w-0 flex-1" aria-label={`Category of part ${i + 1}`}>
                  <SelectValue placeholder="Category…" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value={ANY}>Category…</SelectItem>
                  {choices.map((c) => <SelectItem key={c.id} value={c.name}>{c.name}</SelectItem>)}
                </SelectContent>
              </Select>
              <Input
                type="number" step="0.01" min="0" placeholder="Amount" value={p.amount}
                aria-label={`Amount of part ${i + 1}`}
                onChange={(e) => change(i, { amount: e.target.value })} className="w-32 text-right"
              />
              <Button variant="ghost" size="sm" aria-label={`Remove part ${i + 1}`} disabled={parts.length <= 2} onClick={() => remove(i)}>
                <X className="size-4" />
              </Button>
            </div>
          ))}
          <div className="flex items-center justify-between gap-2 text-sm">
            <Button variant="outline" size="sm" disabled={parts.length >= MAX_PARTS}
              onClick={() => setParts((old) => [...old, { category: '', amount: '' }])}>
              <Plus className="size-4" /> Add part
            </Button>
            <span className={left === 0 ? 'text-muted-foreground' : 'font-medium text-destructive'}>
              {left === 0 ? 'Adds up' : left > 0 ? `${fmtMoneyExact(left / 100)} left to share` : `${fmtMoneyExact(-left / 100)} too much`}
            </span>
          </div>
          {split.isError && <p className="text-sm text-destructive">{(split.error as Error).message}</p>}
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>Cancel</Button>
          <Button disabled={!ready || split.isPending} onClick={() => split.mutate()}>
            {split.isPending ? 'Splitting…' : `Split into ${parts.length}`}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
