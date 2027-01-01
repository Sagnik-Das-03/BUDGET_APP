import { useState } from 'react';
import { Check, ChevronLeft, ChevronRight } from 'lucide-react';
import { calendarMonth, type DayEntry } from '../lib/billsCalendar';
import { fmtMoney, fmtMoneyExact } from '../lib/format';
import type { OccasionalPayment, RecurringPayment } from '../lib/types';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { cn } from '@/lib/utils';

const AHEAD = 11; // this month and the next eleven
const STATE = {
  paid: { word: 'paid', tone: 'text-emerald-700 dark:text-emerald-400' },
  late: { word: 'not seen yet', tone: 'text-amber-700 dark:text-amber-400' },
  expected: { word: 'expected', tone: 'text-muted-foreground' },
};
const today = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
};

function Entry({ e }: { e: DayEntry }) {
  const { word, tone } = STATE[e.state];
  return (
    <li className={cn('truncate text-xs', tone)} title={`${e.name}, ${fmtMoneyExact(e.amount)}, ${word}`}>
      {/* Paid: a tick, not struck through, which reads as cancelled. */}
      {e.state === 'paid' && <Check aria-hidden className="mr-0.5 inline size-3 -translate-y-px" />}
      <span>{e.name}</span>{' '}
      <span className="tabular-nums">{fmtMoney(e.amount)}</span>
      <span className="sr-only">, {word}{e.kind === 'income' ? ', income' : ''}</span>
    </li>
  );
}

/** What repeats, on the days it falls in a month: this month and the next
 *  eleven. A grid on wide screens, a list of the days with something on a phone. */
export function BillsCalendar({ monthly, occasional }: { monthly: RecurringPayment[]; occasional: OccasionalPayment[] }) {
  const now = today();
  const [shift, setShift] = useState(0);
  const start = new Date(Number(now.slice(0, 4)), Number(now.slice(5, 7)) - 1 + shift, 1);
  const year = start.getFullYear(), month = start.getMonth();
  const days = calendarMonth(monthly, occasional, year, month, now);
  const last = new Date(year, month + 1, 0).getDate();
  const lead = (start.getDay() + 6) % 7; // Monday first
  const entries = [...days.values()].flat();
  const out = entries.filter((e) => e.kind !== 'income').reduce((t, e) => t + e.amount, 0);
  const into = entries.filter((e) => e.kind === 'income').reduce((t, e) => t + e.amount, 0);
  const title = start.toLocaleDateString(undefined, { month: 'long', year: 'numeric' });
  const isToday = (d: number) => shift === 0 && d === Number(now.slice(8));
  const weekdays = Array.from({ length: 7 }, (_, i) => new Date(2024, 0, 1 + i).toLocaleDateString(undefined, { weekday: 'short' }));

  return (
    <Card className="gap-3 px-5 py-4" role="region" aria-label="Calendar of what repeats">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-sm font-semibold">Calendar</h2>
          <p className="text-xs text-muted-foreground tabular-nums">
            {title}: {fmtMoney(out)} going out{into > 0 && `, ${fmtMoney(into)} coming in`}
          </p>
        </div>
        <div className="flex items-center gap-1">
          <Button size="icon" variant="ghost" aria-label="Month before" disabled={shift === 0} onClick={() => setShift(shift - 1)}><ChevronLeft /></Button>
          <span className="min-w-32 text-center text-sm font-medium" aria-live="polite">{title}</span>
          <Button size="icon" variant="ghost" aria-label="Month after" disabled={shift === AHEAD} onClick={() => setShift(shift + 1)}><ChevronRight /></Button>
        </div>
      </div>
      <div className="hidden grid-cols-7 gap-px overflow-hidden rounded-md border bg-border sm:grid" aria-hidden>
        {weekdays.map((w) => <div key={w} className="bg-card px-2 py-1 text-xs font-medium text-muted-foreground">{w}</div>)}
        {Array.from({ length: lead }, (_, i) => <div key={`lead${i}`} className="bg-card" />)}
        {Array.from({ length: last }, (_, i) => i + 1).map((d) => (
          <div key={d} className={cn('min-h-20 bg-card p-1.5', isToday(d) && 'ring-2 ring-primary ring-inset')}>
            <div className={cn('text-xs tabular-nums', isToday(d) ? 'font-semibold' : 'text-muted-foreground')}>{d}</div>
            <ul className="mt-0.5 flex flex-col gap-0.5">{(days.get(d) ?? []).map((e) => <Entry key={e.key} e={e} />)}</ul>
          </div>
        ))}
        {Array.from({ length: (7 - ((lead + last) % 7)) % 7 }, (_, i) => <div key={`tail${i}`} className="bg-card" />)}
      </div>
      {/* The same days as a list, read by screen readers on every screen and shown on a phone. */}
      <ol className="flex flex-col divide-y sm:sr-only">
        {[...days.keys()].sort((a, b) => a - b).map((d) => (
          <li key={d} className="flex gap-3 py-2">
            <span className={cn('w-14 shrink-0 text-xs tabular-nums', isToday(d) ? 'font-semibold' : 'text-muted-foreground')}>
              {new Date(year, month, d).toLocaleDateString(undefined, { weekday: 'short', day: 'numeric' })}
            </span>
            <ul className="flex min-w-0 flex-col gap-0.5">{days.get(d)!.map((e) => <Entry key={e.key} e={e} />)}</ul>
          </li>
        ))}
        {days.size === 0 && <li className="py-2 text-sm text-muted-foreground">Nothing repeats this month.</li>}
      </ol>
    </Card>
  );
}
