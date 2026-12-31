import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { api } from '../lib/api';
import { dueIn } from '../lib/dueIn';
import { fmtMoney, fmtMoneyExact } from '../lib/format';
import type { YearlyFund } from '../lib/types';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';

const MONTHS = Array.from({ length: 12 }, (_, i) => new Date(2000, i, 1).toLocaleDateString(undefined, { month: 'long' }));
const dueOn = (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' });
// A target is by a month, not a day.
const byMonth = (iso: string) => `by ${new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, { month: 'long', year: 'numeric' })}`;

/** One fund: its amount and date, how far along it should be by now, and a month's share. */
export function FundRow({ f, readOnly, onRemove, removing }: { f: YearlyFund; readOnly: boolean; onRemove: () => void; removing: boolean }) {
  const share = f.amount ? Math.min(f.saved / f.amount, 1) : 0;
  return (
    <li className="flex flex-wrap items-center gap-x-4 gap-y-1.5 px-5 py-3 text-sm">
      <div className="min-w-0 flex-1 basis-52">
        <div className="truncate font-medium">
          {f.name}{' '}
          <span className="font-normal text-muted-foreground">{f.source === 'found' ? 'found in your payments' : f.source === 'target' ? 'saving up' : 'added by you'}</span>
        </div>
        <div className="text-xs text-muted-foreground">{fmtMoneyExact(f.amount)}, {dueIn(f.months_left)} ({f.source === 'target' ? byMonth(f.due) : dueOn(f.due)})</div>
      </div>
      <div className="w-full basis-72 sm:w-auto">
        <div className="mb-1 flex justify-between gap-3 whitespace-nowrap text-xs tabular-nums">
          <span>{fmtMoney(f.saved)} of {fmtMoney(f.amount)} by now</span>
          <span className="text-muted-foreground">{fmtMoney(f.monthly)} a month</span>
        </div>
        <div className="h-2 overflow-hidden rounded-full bg-muted" role="progressbar" aria-label={`${f.name}: how far along`}
          aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(share * 100)}>
          <div className="h-full rounded-full bg-primary" style={{ width: `${share * 100}%` }} />
        </div>
      </div>
      {!readOnly && f.source !== 'found' && (
        <Button size="sm" variant="ghost" className="text-muted-foreground" disabled={removing}
          aria-label={`Remove ${f.name}`} onClick={onRemove}>Remove</Button>
      )}
    </li>
  );
}

/** Recurring page: costs that come once a year, and how much a month to put
 *  aside for each so the month they're due isn't a shock (app/money/yearly.py).
 *  Nothing is moved: it only says how much and how far along. */
export function YearlyFunds({ readOnly }: { readOnly: boolean }) {
  const queryClient = useQueryClient();
  const funds = useQuery({ queryKey: ['yearly'], queryFn: api.yearly });
  const update = { onSuccess: (d: Awaited<ReturnType<typeof api.yearly>>) => queryClient.setQueryData(['yearly'], d) };
  const [name, setName] = useState('');
  const [amount, setAmount] = useState('');
  const [month, setMonth] = useState(() => String(new Date().getMonth() + 1));
  const [day, setDay] = useState('1');
  const add = useMutation({
    mutationFn: () => api.addYearly(name.trim(), Number(amount), Number(month), Number(day) || 1),
    ...update,
  });
  const remove = useMutation({ mutationFn: (id: string) => api.removeYearly(id), ...update });
  const rows = funds.data?.funds ?? [];
  const error = (add.error ?? remove.error ?? funds.error) as Error | null;
  const save = () => add.mutate(undefined, { onSuccess: () => { setName(''); setAmount(''); } });

  return (
    <Card className="gap-0 py-0">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 px-5 py-4">
        <div>
          <h2 className="text-sm font-semibold">Yearly costs</h2>
          <p className="text-xs text-muted-foreground">
            What comes once a year, spread over the months before it. Nothing is moved: it shows how much to put aside.
          </p>
        </div>
        {rows.length > 0 && (
          <p className="text-sm tabular-nums">
            <span className="font-semibold">{fmtMoney(funds.data!.monthly)}</span> <span className="text-muted-foreground">a month to put aside</span>
          </p>
        )}
      </div>
      <ul className="divide-y border-t">
        {rows.map((f) => (
          <FundRow key={f.key} f={f} readOnly={readOnly} removing={remove.isPending}
            onRemove={() => remove.mutate(f.key.replace(/^added\|/, ''))} />
        ))}
        {funds.isSuccess && rows.length === 0 && (
          <li className="px-5 py-3 text-sm text-muted-foreground">
            None yet. A bill paid about a year apart shows up here by itself once it was paid twice{readOnly ? '.' : ', or add one below.'}
          </li>
        )}
      </ul>
      {!readOnly && (
        <form className="flex flex-wrap items-end gap-2.5 border-t px-5 py-4" onSubmit={(e) => { e.preventDefault(); save(); }}>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="yearly-name">Name</Label>
            <Input id="yearly-name" className="w-44" placeholder="Car insurance" value={name} onChange={(e) => setName(e.target.value)} />
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="yearly-amount">Amount</Label>
            <Input id="yearly-amount" type="number" min="1" className="w-32" value={amount} onChange={(e) => setAmount(e.target.value)} />
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="yearly-month">Due in</Label>
            <select id="yearly-month" className="h-9 rounded-md border border-input bg-background px-2 text-sm"
              value={month} onChange={(e) => setMonth(e.target.value)}>
              {MONTHS.map((m, i) => <option key={m} value={i + 1}>{m}</option>)}
            </select>
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="yearly-day">Day</Label>
            <Input id="yearly-day" type="number" min="1" max="31" className="w-20" value={day} onChange={(e) => setDay(e.target.value)} />
          </div>
          <Button type="submit" disabled={!name.trim() || !(Number(amount) > 0) || add.isPending}>Add yearly cost</Button>
          {error && <span className="text-sm text-destructive">{error.message}</span>}
        </form>
      )}
    </Card>
  );
}
