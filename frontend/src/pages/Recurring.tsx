import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { CheckCircle2, Clock, TrendingDown, TrendingUp, TriangleAlert } from 'lucide-react';
import { api } from '../lib/api';
import { fmtMoney, fmtMoneyExact } from '../lib/format';
import type { OccasionalPayment, RecurringPayment } from '../lib/types';
import { useCapabilities } from '../lib/useCapabilities';
import { useAddExpected } from '../lib/useAddExpected';
import { YearlyFunds } from '@/components/YearlyFunds';
import { BillsByCost } from '@/components/BillsByCost';
import { BillsCalendar } from '@/components/BillsCalendar';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { cn } from '@/lib/utils';

const KINDS: { kind: RecurringPayment['kind']; title: string; paid: string }[] = [
  { kind: 'bill', title: 'Bills and subscriptions', paid: 'Paid' },
  { kind: 'set_aside', title: 'Savings and investments', paid: 'Done' },
  { kind: 'income', title: 'Income', paid: 'Received' },
];

const ordinal = (n: number) => `${n}${n % 100 > 10 && n % 100 < 14 ? 'th' : (['th', 'st', 'nd', 'rd'][n % 10] ?? 'th')}`;
const shortDate = (iso: string) => new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, { day: 'numeric', month: 'short' });

function Status({ p, paid }: { p: RecurringPayment; paid: string }) {
  const { text, tone, Icon } = {
    paid: { text: `${paid} ${shortDate(p.last_date)}`, tone: 'text-emerald-700 dark:text-emerald-400', Icon: CheckCircle2 },
    due: { text: `Expected around the ${ordinal(p.day)}`, tone: 'text-muted-foreground', Icon: Clock },
    missing: { text: `Not seen this month, last ${shortDate(p.last_date)}`, tone: 'text-amber-700 dark:text-amber-400', Icon: TriangleAlert },
  }[p.status];
  return <span className={cn('inline-flex items-center gap-1.5', tone)}><Icon className="size-3.5 shrink-0" /> {text}</span>;
}

function PriceChange({ p }: { p: RecurringPayment }) {
  const up = p.amount > p.was!;
  const Icon = up ? TrendingUp : TrendingDown;
  const good = up === (p.kind !== 'bill');
  return (
    <div className={cn('inline-flex items-center gap-1 text-xs', good ? 'text-emerald-700 dark:text-emerald-400' : 'text-destructive')}>
      <Icon className="size-3" /> was {fmtMoneyExact(p.was)}
    </div>
  );
}

function OccasionalStatus({ o }: { o: OccasionalPayment }) {
  const { text, tone, Icon } = {
    paid: { text: `Paid ${shortDate(o.last_date)}`, tone: 'text-emerald-700 dark:text-emerald-400', Icon: CheckCircle2 },
    upcoming: { text: `Next around ${shortDate(o.next_date)}`, tone: 'text-muted-foreground', Icon: Clock },
    due: { text: `Due around ${shortDate(o.next_date)}`, tone: 'text-foreground', Icon: Clock },
    missing: { text: `Expected ${shortDate(o.next_date)}, not seen yet`, tone: 'text-amber-700 dark:text-amber-400', Icon: TriangleAlert },
  }[o.status];
  return <span className={cn('inline-flex items-center gap-1.5', tone)}><Icon className="size-3.5 shrink-0" /> {text}</span>;
}

/** What repeats every month, or every three or twelve, found from the transactions (dashboard/recurring.py). */
export function Recurring() {
  const { readOnly, has } = useCapabilities();
  const queryClient = useQueryClient();
  const list = useQuery({ queryKey: ['recurring'], queryFn: api.recurring });
  const ignore = useMutation({
    mutationFn: ({ key, ignored }: { key: string; ignored: boolean }) => api.ignoreRecurring(key, ignored),
    onSuccess: (d) => {
      queryClient.setQueryData(['recurring'], d);
      queryClient.invalidateQueries({ queryKey: ['forecast'] });
    },
  });
  const add = useAddExpected();
  const failed = list.error ?? ignore.error ?? add.error;
  const addButton = (key: string, name: string) => (
    <Button size="sm" variant="outline" disabled={add.isPending} aria-label={`Add ${name}, dated today`}
      title="Save a copy of its last payment, dated today" onClick={() => add.mutate(key)}>Add</Button>
  );

  return (
    <div>
      <h1 className="text-2xl font-semibold tracking-tight">Recurring</h1>
      <p className="mb-5 text-sm text-muted-foreground">What repeats every month, or every few months, found in your transactions. The month-end forecast uses the monthly ones.</p>
      {failed && <Card className="mb-4"><CardContent className="text-sm text-destructive">{(failed as Error).message}</CardContent></Card>}
      {list.data && (
        <div className="flex flex-col gap-4">
          {!list.data.items.length && (
            <Card><CardContent className="text-sm text-muted-foreground">Nothing found yet. Something shows up here once it was paid in three different months.</CardContent></Card>
          )}
          {(list.data.items.length > 0 || (list.data.occasional ?? []).length > 0) && (
            <BillsCalendar monthly={list.data.items} occasional={list.data.occasional ?? []} />
          )}
          <BillsByCost monthly={list.data.items} occasional={list.data.occasional ?? []} />
          {KINDS.map(({ kind, title, paid }) => {
            const items = list.data.items.filter((p) => p.kind === kind);
            const monthly = items.reduce((sum, p) => sum + p.amount, 0);
            return items.length > 0 && (
              <Card key={kind} className="gap-0 py-0">
                <div className="flex flex-wrap items-baseline justify-between gap-x-4 px-5 py-4">
                  <h2 className="text-sm font-semibold">{title}</h2>
                  <p className="text-sm tabular-nums">
                    <span className="font-semibold">{fmtMoney(monthly)}</span>{' '}
                    <span className="text-muted-foreground">a month, {fmtMoney(monthly * 12)} a year</span>
                  </p>
                </div>
                <ul className="divide-y border-t">
                  {items.map((p) => (
                    <li key={p.key} className="flex flex-wrap items-center gap-x-4 gap-y-1 px-5 py-3 text-sm">
                      <div className="min-w-0 flex-1 basis-52">
                        <div className="truncate font-medium">{p.name} <span className="font-normal text-muted-foreground">{p.category}</span></div>
                        <div className="text-xs"><Status p={p} paid={paid} /></div>
                      </div>
                      <div className="text-right">
                        <div className="font-medium tabular-nums">{fmtMoneyExact(p.amount)}</div>
                        {p.was !== null && <PriceChange p={p} />}
                      </div>
                      {!readOnly && p.status !== 'paid' && addButton(p.key, p.name)}
                      {!readOnly && (
                        <Button
                          size="sm" variant="ghost" className="text-muted-foreground" disabled={ignore.isPending}
                          aria-label={`${p.name} is not recurring`} onClick={() => ignore.mutate({ key: p.key, ignored: true })}
                        >
                          Not recurring
                        </Button>
                      )}
                    </li>
                  ))}
                </ul>
              </Card>
            );
          })}
          {(list.data.occasional ?? []).length > 0 && (() => {
            const occasional = list.data.occasional ?? [];
            const yearly = occasional.reduce((sum, o) => sum + o.amount * (12 / o.every), 0);
            return (
              <Card className="gap-0 py-0">
                <div className="flex flex-wrap items-baseline justify-between gap-x-4 px-5 py-4">
                  <h2 className="text-sm font-semibold">Every few months</h2>
                  <p className="text-sm tabular-nums">
                    <span className="font-semibold">{fmtMoney(yearly)}</span>{' '}
                    <span className="text-muted-foreground">a year, {fmtMoney(yearly / 12)} a month to set aside</span>
                  </p>
                </div>
                <ul className="divide-y border-t">
                  {occasional.map((o) => (
                    <li key={o.key} className="flex flex-wrap items-center gap-x-4 gap-y-1 px-5 py-3 text-sm">
                      <div className="min-w-0 flex-1 basis-52">
                        <div className="truncate font-medium">{o.name} <span className="font-normal text-muted-foreground">{o.category}, {o.every === 12 ? 'yearly' : 'every 3 months'}</span></div>
                        <div className="text-xs"><OccasionalStatus o={o} /></div>
                      </div>
                      <div className="font-medium tabular-nums">{fmtMoneyExact(o.amount)}</div>
                      {!readOnly && (o.status === 'due' || o.status === 'missing') && addButton(o.key, o.name)}
                      {!readOnly && (
                        <Button
                          size="sm" variant="ghost" className="text-muted-foreground" disabled={ignore.isPending}
                          aria-label={`${o.name} is not recurring`} onClick={() => ignore.mutate({ key: o.key, ignored: true })}
                        >
                          Not recurring
                        </Button>
                      )}
                    </li>
                  ))}
                </ul>
              </Card>
            );
          })()}
          {list.data.ignored.length > 0 && (
            <Card className="gap-2 px-5 py-4 text-sm">
              <h2 className="font-semibold">Marked as not recurring</h2>
              <ul className="flex flex-col gap-1">
                {list.data.ignored.map((p) => (
                  <li key={p.key} className="flex items-center justify-between gap-3">
                    <span className="min-w-0 truncate text-muted-foreground">{p.name}, {fmtMoneyExact(p.amount)}</span>
                    {!readOnly && (
                      <Button size="sm" variant="ghost" disabled={ignore.isPending} aria-label={`Put ${p.name} back`} onClick={() => ignore.mutate({ key: p.key, ignored: false })}>
                        Put back
                      </Button>
                    )}
                  </li>
                ))}
              </ul>
            </Card>
          )}
          {has('yearly') && <YearlyFunds readOnly={readOnly} />}
        </div>
      )}
    </div>
  );
}
