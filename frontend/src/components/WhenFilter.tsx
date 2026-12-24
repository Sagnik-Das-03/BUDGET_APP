import { useState } from 'react';
import { CalendarDays, ChevronDown, ChevronLeft, ChevronRight } from 'lucide-react';
import { addDays, fyLabel, fySpan, monthSpan, quarterSpan, shiftMonthValue, thisMonthValue, todayValue, yearBounds } from '../lib/dates';
import type { Period } from './SpendingMap';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover';

/** A year, a month ("1" to "12"; without a year, that month of every year), or days. */
export interface When { year: string; month: string; from: string; to: string }

const write = (iso: string, o: Intl.DateTimeFormatOptions) => new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, o);
const day = (iso: string) => write(iso, { day: 'numeric', month: 'short', year: 'numeric' });
const monthOf = (year: string, month: string) => `${year}-${month.padStart(2, '0')}`;

export function describeWhen({ year, month, from, to }: When): string {
  if (from && to) return from === to ? day(from) : `${day(from)} – ${day(to)}`;
  if (from || to) return from ? `From ${day(from)}` : `Until ${day(to)}`;
  if (month) {
    const name = write(`${monthOf('2026', month)}-01`, { month: 'long' });
    return year ? `${name} ${year}` : `Every ${name}`;
  }
  return year || 'All time';
}

/** One control for the year, the month and the days. */
export function WhenFilter({ when, onPeriod, onDates }: {
  when: When;
  /** Null is all time. */
  onPeriod: (p: Period | null) => void;
  /** Either end can stay open. */
  onDates: (from: string, to: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const [shownYear, setShownYear] = useState(Number(thisMonthValue().slice(0, 4)));
  const today = todayValue();
  const thisMonth = thisMonthValue();
  const { from, to } = when;
  const ready: { name: string; period: Period | null }[] = [
    { name: 'This month', period: monthSpan(thisMonth) },
    { name: 'Last month', period: monthSpan(shiftMonthValue(thisMonth, -1)) },
    { name: 'This quarter', period: quarterSpan(thisMonth) },
    { name: 'Last quarter', period: quarterSpan(thisMonth, -1) },
    { name: 'This year', period: yearBounds(today.slice(0, 4)) },
    { name: `This FY (${fyLabel(fySpan(thisMonth).date_from).slice(3)})`, period: fySpan(thisMonth) },
    { name: `Last FY (${fyLabel(fySpan(thisMonth, -1).date_from).slice(3)})`, period: fySpan(thisMonth, -1) },
    { name: 'All time', period: null },
    { name: 'Today', period: { date_from: today, date_to: today } },
    { name: 'Yesterday', period: { date_from: addDays(today, -1), date_to: addDays(today, -1) } },
    { name: 'Last 7 days', period: { date_from: addDays(today, -6), date_to: today } },
    { name: 'Last 30 days', period: { date_from: addDays(today, -29), date_to: today } },
  ];

  function change(next: boolean) {
    if (next) setShownYear(Number((from || to || when.year || thisMonth).slice(0, 4)) || Number(thisMonth.slice(0, 4)));
    setOpen(next);
  }
  function choose(period: Period | null) {
    onPeriod(period);
    setOpen(false);
  }

  return (
    <Popover open={open} onOpenChange={change}>
      <PopoverTrigger asChild>
        <Button variant="outline" size="sm" aria-label={`Time: ${describeWhen(when)}`}>
          <CalendarDays className="size-3.5 opacity-60" /> {describeWhen(when)} <ChevronDown className="size-3.5 opacity-60" />
        </Button>
      </PopoverTrigger>
      <PopoverContent align="start" className="w-80 space-y-3 p-3">
        <div className="grid grid-cols-2 gap-1">
          {ready.map((r) => (
            <Button key={r.name} variant="ghost" size="sm" className="justify-start font-normal" onClick={() => choose(r.period)}>{r.name}</Button>
          ))}
        </div>
        <div className="border-t pt-3">
          <div className="mb-2 flex items-center justify-between">
            <Button variant="ghost" size="icon-sm" aria-label="Previous year" onClick={() => setShownYear(shownYear - 1)}><ChevronLeft /></Button>
            <Button variant="ghost" size="sm" title={`All of ${shownYear}`} onClick={() => choose(yearBounds(String(shownYear)))}>{shownYear}</Button>
            <Button variant="ghost" size="icon-sm" aria-label="Next year" onClick={() => setShownYear(shownYear + 1)}><ChevronRight /></Button>
          </div>
          <div className="grid grid-cols-4 gap-1">
            {Array.from({ length: 12 }, (_, i) => monthOf(String(shownYear), String(i + 1))).map((m) => (
              <Button
                key={m} variant="ghost" size="sm" className="font-normal aria-pressed:bg-accent aria-pressed:font-semibold aria-pressed:text-accent-foreground"
                aria-label={write(`${m}-01`, { month: 'long', year: 'numeric' })}
                aria-pressed={!from && !to && !!when.month && m === monthOf(when.year, when.month)} onClick={() => choose(monthSpan(m))}
              >
                {write(`${m}-01`, { month: 'short' })}
              </Button>
            ))}
          </div>
        </div>
        <div className="grid grid-cols-[auto_1fr] items-center gap-2 border-t pt-3">
          <Label htmlFor="date-from" className="text-xs text-muted-foreground">From</Label>
          <Input id="date-from" type="date" value={from} onChange={(e) => onDates(e.target.value, to && to < e.target.value ? e.target.value : to)} />
          <Label htmlFor="date-to" className="text-xs text-muted-foreground">To</Label>
          <Input id="date-to" type="date" value={to} min={from || undefined} onChange={(e) => onDates(from, e.target.value)} />
        </div>
      </PopoverContent>
    </Popover>
  );
}
