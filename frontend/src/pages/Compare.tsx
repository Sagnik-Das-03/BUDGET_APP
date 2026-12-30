import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { ChevronRight } from 'lucide-react';
import { api, type DateBounds } from '../lib/api';
import { addDays, fySpan, monthToDateBounds, quarterSpan, shiftMonthValue, thisMonthValue, thisWeekValue, todayValue, weekBounds } from '../lib/dates';

const daysBetween = (a: string, b: string) => Math.round((Date.parse(`${b}T00:00:00Z`) - Date.parse(`${a}T00:00:00Z`)) / 86400000);
const minDay = (a: string, b: string) => (a < b ? a : b);
import { fmtMoney, fmtMoneyExact, fmtMoneySigned, fmtPct } from '../lib/format';
import type { CategoryDrilldownNode } from '../lib/types';
import { ChangeBar } from '../components/ChangeBar';
import { PeriodPicker, type PeriodValue } from '../components/PeriodPicker';
import { resolvePeriod } from '../lib/period';
import { Card, CardContent } from '@/components/ui/card';
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group';
import { cn } from '@/lib/utils';

type Span = { date_from: string; date_to: string };
const SHOWN = 8; // transactions per category and period

const day = (iso: string) => new Date(`${iso}T00:00:00`);

/** Both always cover the same days, so a period that has only begun isn't
 * held against a complete one. */
function presets(): { key: string; label: string; now: Span; before: Span }[] {
  const today = todayValue();
  const month = thisMonthValue();
  const date = Number(today.slice(8));
  const monday = weekBounds(thisWeekValue()).date_from;
  const year = Number(today.slice(0, 4));
  const lastYear = `${year - 1}${today.slice(4) === '-02-29' ? '-02-28' : today.slice(4)}`;
  const now = { date_from: `${month}-01`, date_to: today };
  const quarter = quarterSpan(month), lastQuarter = quarterSpan(month, -1);
  const fy = fySpan(month), lastFy = fySpan(month, -1);
  return [
    { key: 'month', label: 'Last month', now, before: monthToDateBounds(shiftMonthValue(month, -1), date) },
    { key: 'year-ago', label: 'Same month last year', now, before: monthToDateBounds(shiftMonthValue(month, -12), date) },
    { key: 'week', label: 'Last week', now: { date_from: monday, date_to: today }, before: { date_from: addDays(monday, -7), date_to: addDays(today, -7) } },
    { key: 'year', label: 'Last year', now: { date_from: `${year}-01-01`, date_to: today }, before: { date_from: `${year - 1}-01-01`, date_to: lastYear } },
    // Up to the same number of days into the quarter or financial year before.
    { key: 'quarter', label: 'Last quarter', now: { date_from: quarter.date_from, date_to: today },
      before: { date_from: lastQuarter.date_from, date_to: minDay(addDays(lastQuarter.date_from, daysBetween(quarter.date_from, today)), lastQuarter.date_to) } },
    { key: 'fy', label: 'Last financial year', now: { date_from: fy.date_from, date_to: today },
      before: { date_from: lastFy.date_from, date_to: `${Number(today.slice(0, 4)) - 1}${today.slice(4) === '-02-29' ? '-02-28' : today.slice(4)}` } },
  ];
}

/** "Dec 1 – 19, 2026", in the browser's own order. */
const dates = new Intl.DateTimeFormat(undefined, { day: 'numeric', month: 'short', year: 'numeric' });
const spanLabel = (s: Span) => dates.formatRange(...([day(s.date_from), day(s.date_to)].sort((a, b) => +a - +b) as [Date, Date]));

const monthChoice = (month: string): PeriodValue => ({ type: 'month', month, week: thisWeekValue(), year: month.slice(0, 4), from: '', to: '' });

function Figure({ label, now, before, share = false, upIsBad = false }: {
  label: string; now: number; before: number; share?: boolean; upIsBad?: boolean;
}) {
  const diff = now - before;
  const same = Math.abs(diff) < (share ? 0.0005 : 0.5);
  const points = Math.abs(diff * 100).toFixed(1);
  return (
    <Card className="gap-1 px-4 py-3.5">
      <div className="truncate text-xs text-muted-foreground">{label}</div>
      <div className="text-xl font-semibold">{share ? fmtPct(now) : fmtMoney(now)}</div>
      <div className="text-xs">
        {same ? <span className="text-muted-foreground">No change</span> : (
          <>
            <span className={cn('font-medium', diff > 0 !== upIsBad ? 'text-emerald-700 dark:text-emerald-400' : 'text-destructive')}>
              {share ? `${diff > 0 ? 'up' : 'down'} ${points} points` : fmtMoneySigned(diff)}
            </span>{' '}
            <span className="text-muted-foreground">from {share ? fmtPct(before) : fmtMoney(before)}</span>
          </>
        )}
      </div>
    </Card>
  );
}

function Transactions({ title, node }: { title: string; node?: CategoryDrilldownNode }) {
  const rows = node?.children ?? [];
  const rest = rows.slice(SHOWN);
  return (
    <div className="min-w-0">
      <div className="mb-1.5 text-xs font-medium text-muted-foreground">{title}</div>
      {!rows.length && <p className="text-muted-foreground">Nothing</p>}
      <ul className="flex flex-col gap-1">
        {rows.slice(0, SHOWN).map((c, i) => (
          <li key={i} className="flex justify-between gap-3">
            <span className="min-w-0 truncate" title={c.name}>{c.name}</span>
            <span className="tabular-nums">{fmtMoneyExact(c.value)}</span>
          </li>
        ))}
        {rest.length > 0 && (
          <li className="flex justify-between gap-3 text-muted-foreground">
            <span>{rest.length} smaller</span>
            <span className="tabular-nums">{fmtMoneyExact(rest.reduce((sum, c) => sum + c.value, 0))}</span>
          </li>
        )}
      </ul>
    </div>
  );
}

export function Compare() {
  const [choice, setChoice] = useState('month');
  const [own, setOwn] = useState({ now: monthChoice(shiftMonthValue(thisMonthValue(), -1)), before: monthChoice(shiftMonthValue(thisMonthValue(), -2)) });
  const ready = presets();
  const preset = ready.find((p) => p.key === choice);
  const now: Span | null = preset?.now ?? resolvePeriod(own.now);
  const before: Span | null = preset?.before ?? resolvePeriod(own.before);

  return (
    <>
      <h1 className="text-2xl font-semibold tracking-tight">Compare</h1>
      <p className="mb-4 text-sm text-muted-foreground">What changed between two periods, and which transactions made the difference.</p>
      <div className="mb-5 flex flex-wrap items-center gap-3 text-sm">
        <span className="text-muted-foreground">Compare with</span>
        <ToggleGroup type="single" variant="outline" size="sm" aria-label="Compare with" value={choice} onValueChange={(v) => v && setChoice(v)} className="flex-wrap bg-card">
          {ready.map((p) => <ToggleGroupItem key={p.key} value={p.key} className="px-3 text-xs sm:text-sm">{p.label}</ToggleGroupItem>)}
          <ToggleGroupItem value="own" className="px-3 text-xs sm:text-sm">Any two</ToggleGroupItem>
        </ToggleGroup>
      </div>
      {!preset && (
        <div className="mb-5 grid gap-4 md:grid-cols-2">
          <PeriodPicker title="This period" value={own.now} onChange={(v) => setOwn({ ...own, now: v })} />
          <PeriodPicker title="Compared with" value={own.before} onChange={(v) => setOwn({ ...own, before: v })} />
        </div>
      )}
      {now && before
        ? <Difference now={now} before={before} />
        : <p className="py-8 text-center text-sm text-muted-foreground">Choose both periods.</p>}
    </>
  );
}

function Difference({ now, before }: { now: Span; before: Span }) {
  const [open, setOpen] = useState<string | null>(null);
  const bounds = (s: Span): DateBounds => ({ date_from: s.date_from, date_to: s.date_to });
  const key = (s: Span) => `${s.date_from}/${s.date_to}`;
  const sumNow = useQuery({ queryKey: ['compareSummary', key(now)], queryFn: () => api.summary('custom', bounds(now)) });
  const sumBefore = useQuery({ queryKey: ['compareSummary', key(before)], queryFn: () => api.summary('custom', bounds(before)) });
  const treeNow = useQuery({ queryKey: ['compareTree', key(now)], queryFn: () => api.categoryDrilldown('custom', 'Expense', bounds(now)) });
  const treeBefore = useQuery({ queryKey: ['compareTree', key(before)], queryFn: () => api.categoryDrilldown('custom', 'Expense', bounds(before)) });
  const categories = useQuery({ queryKey: ['categories'], queryFn: api.listCategories });

  const failed = [sumNow, sumBefore, treeNow, treeBefore, categories].find((q) => q.isError);
  if (failed) return <Card><CardContent className="text-sm text-destructive">{(failed.error as Error).message}</CardContent></Card>;
  const [a, b] = [sumNow.data, sumBefore.data];
  if (!a || !b || !treeNow.data || !treeBefore.data || !categories.data) return null;

  const empty = [{ sum: a, span: now }, { sum: b, span: before }].find(({ sum }) => !sum.income && !sum.expenses && !sum.sip && !sum.cash_savings);
  if (empty) return <Card><CardContent className="text-sm text-muted-foreground">Nothing is recorded for {spanLabel(empty.span)}, so there is nothing to compare.</CardContent></Card>;

  // Money set aside isn't spending; it has its own figures above the list.
  const setAside = new Set(categories.data.filter((c) => !c.counts_as_expense).map((c) => c.name));
  const names = new Set([...treeNow.data, ...treeBefore.data].map((n) => n.name).filter((n) => !setAside.has(n)));
  const rows = [...names].map((name) => {
    const [one, two] = [treeNow.data.find((n) => n.name === name), treeBefore.data.find((n) => n.name === name)];
    return { name, one, two, now: one?.value ?? 0, before: two?.value ?? 0, by: (one?.value ?? 0) - (two?.value ?? 0) };
  }).sort((x, y) => Math.abs(y.by) - Math.abs(x.by) || x.name.localeCompare(y.name));
  const widest = Math.max(...rows.map((r) => Math.abs(r.by)), 1);

  const [labelNow, labelBefore] = [spanLabel(now), spanLabel(before)];
  const diff = a.expenses - b.expenses;
  // The ones that pushed the total the way it went.
  const causes = rows.filter((r) => Math.abs(r.by) >= 0.5 && r.by > 0 === diff > 0).slice(0, 2);

  return (
    <div className="flex flex-col gap-4">
      <Card className="gap-1 px-5 py-4">
        <p className="text-lg font-semibold">
          {Math.abs(diff) < 0.5 ? 'You spent the same in both periods' : `You spent ${fmtMoney(Math.abs(diff))} ${diff > 0 ? 'more' : 'less'}`}
        </p>
        <p className="text-sm text-muted-foreground">
          {labelNow}, compared with {labelBefore}.
          {Math.abs(diff) >= 0.5 && causes.map((c, i) => (
            <span key={c.name}>{i ? ' and ' : ' Mostly '}{c.name} <span className="whitespace-nowrap">({fmtMoneySigned(c.by)}){i === causes.length - 1 && '.'}</span></span>
          ))}
        </p>
      </Card>

      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-5">
        <Figure label="Income" now={a.income} before={b.income} />
        <Figure label="Expenses" now={a.expenses} before={b.expenses} upIsBad />
        <Figure label="Investments" now={a.sip} before={b.sip} />
        <Figure label="Savings" now={a.cash_savings} before={b.cash_savings} />
        <Figure label="Share of income saved" now={a.savings_rate} before={b.savings_rate} share />
      </div>

      <Card className="gap-0 py-0">
        <div className="px-5 py-4">
          <h2 className="text-sm font-semibold">What made the difference</h2>
          <p className="text-xs text-muted-foreground">Open a category to see its transactions in both periods.</p>
        </div>
        {!rows.length && <p className="border-t px-5 py-8 text-center text-sm text-muted-foreground">Nothing spent in either period.</p>}
        <ul className="divide-y border-t">
          {rows.map((r) => (
            <li key={r.name} className="text-sm">
              <button
                type="button" aria-expanded={open === r.name} onClick={() => setOpen(open === r.name ? null : r.name)}
                className="grid w-full grid-cols-[1rem_minmax(0,1fr)_auto] items-center gap-x-3 gap-y-1 px-5 py-3 text-left hover:bg-muted/50 md:grid-cols-[1rem_minmax(0,11rem)_1fr_13rem_6.5rem]"
              >
                <ChevronRight className={cn('size-4 text-muted-foreground transition-transform', open === r.name && 'rotate-90')} />
                <span className="truncate font-medium">{r.name}</span>
                <span className="hidden md:block"><ChangeBar by={r.by} widest={widest} /></span>
                <span className="col-start-2 row-start-2 text-xs text-muted-foreground tabular-nums md:col-start-auto md:row-start-auto md:text-right md:text-sm">
                  {fmtMoney(r.before)} → {fmtMoney(r.now)}
                </span>
                <span className={cn('text-right font-medium tabular-nums', Math.abs(r.by) < 0.5 ? 'text-muted-foreground' : r.by > 0 ? 'text-destructive' : 'text-emerald-700 dark:text-emerald-400')}>
                  {Math.abs(r.by) < 0.5 ? 'Same' : fmtMoneySigned(r.by)}
                </span>
              </button>
              {open === r.name && (
                <div className="grid gap-5 bg-muted/30 px-5 py-4 md:grid-cols-2 md:pl-12">
                  <Transactions title={labelNow} node={r.one} />
                  <Transactions title={labelBefore} node={r.two} />
                </div>
              )}
            </li>
          ))}
        </ul>
      </Card>
    </div>
  );
}
