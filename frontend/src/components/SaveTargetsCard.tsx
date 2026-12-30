import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { PiggyBank } from 'lucide-react';
import { api } from '@/lib/api';
import { fmtMoney } from '@/lib/format';
import type { SaveTargets } from '@/lib/types';
import { FundRow } from '@/components/YearlyFunds';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';

const nextMonth = () => {
  const d = new Date();
  d.setMonth(d.getMonth() + 1);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`;
};

/** Dashboard: things to save up for once, by a month (app/money/yearly.py,
 *  targets). Like the yearly costs, nothing is moved: each says how much a
 *  month to put aside, from the day it was added, and how far along it
 *  should be by now. It ends after its month. */
export function SaveTargetsCard({ readOnly }: { readOnly: boolean }) {
  const queryClient = useQueryClient();
  const targets = useQuery({ queryKey: ['saveTargets'], queryFn: api.saveTargets });
  const update = { onSuccess: (d: SaveTargets) => queryClient.setQueryData(['saveTargets'], d) };
  const [name, setName] = useState('');
  const [amount, setAmount] = useState('');
  const [by, setBy] = useState(nextMonth);
  const add = useMutation({ mutationFn: () => api.addSaveTarget(name.trim(), Number(amount), `${by}-01`), ...update });
  const remove = useMutation({ mutationFn: (id: string) => api.removeSaveTarget(id), ...update });
  const rows = targets.data?.targets ?? [];
  const error = (add.error ?? remove.error) as Error | null;
  if (!targets.data || (readOnly && !rows.length)) return null;

  return (
    <Card className="gap-0 py-0" role="region" aria-label="Saving up for">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 px-5 py-4">
        <div>
          <h2 className="flex items-center gap-2 text-sm font-semibold"><PiggyBank className="size-4 text-primary" aria-hidden="true" /> Saving up for</h2>
          <p className="text-xs text-muted-foreground">Something to have by a month, spread over the months until then. Nothing is moved: it shows how much to put aside.</p>
        </div>
        {rows.length > 0 && (
          <p className="text-sm tabular-nums">
            <span className="font-semibold">{fmtMoney(targets.data.monthly)}</span> <span className="text-muted-foreground">a month</span>
          </p>
        )}
      </div>
      {rows.length > 0 && (
        <ul className="divide-y border-t">
          {rows.map((f) => (
            <FundRow key={f.key} f={f} readOnly={readOnly} removing={remove.isPending}
              onRemove={() => { add.reset(); remove.mutate(f.key.replace(/^target\|/, '')); }} />
          ))}
        </ul>
      )}
      {!readOnly && (
        <form className="flex flex-wrap items-end gap-2.5 border-t px-5 py-4"
          onSubmit={(e) => { e.preventDefault(); add.mutate(undefined, { onSuccess: () => { setName(''); setAmount(''); } }); }}>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="target-name">For</Label>
            <Input id="target-name" className="w-44" placeholder="New laptop" maxLength={80} value={name} onChange={(e) => setName(e.target.value)} />
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="target-amount">Amount</Label>
            <Input id="target-amount" type="number" min="1" className="w-32" value={amount} onChange={(e) => setAmount(e.target.value)} />
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="target-by">By</Label>
            <Input id="target-by" type="month" className="w-40" value={by} onChange={(e) => setBy(e.target.value)} />
          </div>
          <Button type="submit" disabled={!name.trim() || !(Number(amount) > 0) || !by || add.isPending}>Add target</Button>
          {error && <span className="text-sm text-destructive">{error.message}</span>}
        </form>
      )}
    </Card>
  );
}
