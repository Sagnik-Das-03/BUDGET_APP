import { useEffect, useRef, useState, type ReactNode } from 'react';
import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { ChevronLeft, ChevronRight, Minus, Plus } from 'lucide-react';
import { api, type QueryValue } from '../lib/api';
import { addDays, monthSpan, todayValue, weekday, yearBounds } from '../lib/dates';
import { fmtMoney } from '../lib/format';
import { MASK } from '../lib/mask';
import type { SpendingDay } from '../lib/types';
import { useLocalStorage } from '../lib/useLocalStorage';
import { Button } from '@/components/ui/button';
import { Checkbox } from '@/components/ui/checkbox';
import { cn } from '@/lib/utils';

export interface Period { date_from: string; date_to: string }

const YEAR = 0, MONTH = 1, WEEK = 2;
const FULL = 3; // times a usual day, and it's as red as it gets
const ITEMS = 3; // per day in a week

const write = (iso: string, o: Intl.DateTimeFormatOptions) => new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, o);
const number = (iso: string) => Number(iso.slice(8));
const monday = (iso: string) => addDays(iso, -weekday(iso));
// 5 January 2026 is a Monday.
const WEEKDAYS = Array.from({ length: 7 }, (_, i) => write(addDays('2026-01-05', i), { weekday: 'short' }));

function periodOf(zoom: number, at: string): Period {
  if (zoom === YEAR) return yearBounds(at.slice(0, 4));
  if (zoom === MONTH) return monthSpan(at.slice(0, 7));
  return { date_from: monday(at), date_to: addDays(monday(at), 6) };
}

function daysOf({ date_from, date_to }: Period): string[] {
  const out: string[] = [];
  for (let d = date_from; d <= date_to; d = addDays(d, 1)) out.push(d);
  return out;
}

function colour(amount: number, usual: number | null): string {
  const times = usual ? amount / usual : 0;
  return times <= 1
    ? `color-mix(in oklab, var(--heat-usual) ${times * 100}%, var(--heat-low))`
    : `color-mix(in oklab, var(--heat-high) ${Math.min((times - 1) / (FULL - 1), 1) * 100}%, var(--heat-usual))`;
}

/** Spending by day, green to red against a usual day (dashboard/days.py).
 * Zooms between a year, a month and a week. */
export function SpendingMap({ filters = {}, revealed = true, shown = null, onShow, onDay, title }: {
  filters?: Record<string, QueryValue>;
  revealed?: boolean;
  /** What the page shows; the map goes there. */
  shown?: Period | null;
  /** The map went somewhere else. */
  onShow?: (p: Period) => void;
  onDay: (day: string) => void;
  title?: (p: Period) => ReactNode;
}) {
  const [zoom, setZoom] = useState(MONTH);
  const [at, setAt] = useState(todayValue);
  const [wentIn, setWentIn] = useState(true);
  const [withBills, setWithBills] = useLocalStorage('spendingMap.bills', false);
  const box = useRef<HTMLDivElement>(null);
  const year = at.slice(0, 4);
  const { data, error } = useQuery({
    queryKey: ['transactions', 'days', year, filters],
    queryFn: () => api.spendingDays(Number(year), filters),
    placeholderData: keepPreviousData,
  });

  const period = periodOf(zoom, at);
  const picked = shown && shown.date_from === shown.date_to ? shown.date_from : null;

  useEffect(() => {
    if (!shown || !/^[12]\d{3}-/.test(shown.date_from)) return;
    const { date_from: from, date_to: to } = shown;
    const exact = [YEAR, MONTH, WEEK].find((z) => periodOf(z, from).date_from === from && periodOf(z, from).date_to === to);
    const visible = from >= period.date_from && from <= period.date_to;
    if (visible && (exact === undefined || exact === zoom)) return;
    const today = todayValue();
    setZoom(exact ?? MONTH);
    setAt(today >= from && today <= to ? today : from);
    // Only when the page goes somewhere, not when the map does.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [shown?.date_from, shown?.date_to]);

  function go(nextZoom: number, nextAt: string) {
    setWentIn(nextZoom >= zoom);
    setZoom(nextZoom);
    setAt(nextAt);
    onShow?.(periodOf(nextZoom, nextAt));
  }
  function zoomBy(by: number) {
    const next = zoom + by;
    if (next < YEAR || next > WEEK) return;
    go(next, picked && picked >= period.date_from && picked <= period.date_to ? picked : at);
  }

  // Pinch, or Ctrl and the wheel (a trackpad's pinch comes in as that too). React
  // adds these as passive, and then the browser would zoom the page as well.
  const latest = useRef(zoomBy);
  useEffect(() => { latest.current = zoomBy; });
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    let last = 0, apart = 0;
    const gap = (e: TouchEvent) => Math.hypot(e.touches[0].clientX - e.touches[1].clientX, e.touches[0].clientY - e.touches[1].clientY);
    const wheel = (e: WheelEvent) => {
      if (!e.ctrlKey) return;
      e.preventDefault();
      if (Date.now() - last < 350) return;
      last = Date.now();
      latest.current(e.deltaY < 0 ? 1 : -1);
    };
    const start = (e: TouchEvent) => { apart = e.touches.length === 2 ? gap(e) : 0; };
    const move = (e: TouchEvent) => {
      if (e.touches.length !== 2) return;
      e.preventDefault();
      const by = apart ? gap(e) / apart : 1;
      if (by > 1.3 || by < 0.75) { apart = 0; latest.current(by > 1 ? 1 : -1); }
    };
    el.addEventListener('wheel', wheel, { passive: false });
    el.addEventListener('touchstart', start, { passive: true });
    el.addEventListener('touchmove', move, { passive: false });
    return () => {
      el.removeEventListener('wheel', wheel);
      el.removeEventListener('touchstart', start);
      el.removeEventListener('touchmove', move);
    };
  }, []);

  const today = data?.today ?? todayValue();
  const first = data?.first ?? today;
  const byDay = new Map((data?.days ?? []).map((d) => [d.date, d]));
  const due = new Map((data?.due ?? []).map((d) => [d.date, d]));
  // Filtered to bills only, there is nothing else to colour.
  const onlyBills = !!data && data.usual === null && data.usual_with_bills !== null;
  const counted = withBills || onlyBills;
  const usual = (counted ? data?.usual_with_bills : data?.usual) ?? null;
  const amount = (d?: SpendingDay) => (d ? d.spent + (counted ? d.bills : 0) : 0);
  const money = (v: number) => (revealed ? fmtMoney(v) : MASK);
  const short = (v: number) => (!revealed ? '••' : v < 1000 ? String(Math.round(v)) : `${Number((v / 1000).toFixed(v < 10000 ? 1 : 0))}k`);
  const known = (d: string) => d >= first && d <= today;
  const fill = (d: string) => ({ background: colour(amount(byDay.get(d)), usual) });
  const label = (d: string) => `${write(d, { weekday: 'long', day: 'numeric', month: 'long' })}, ${money(amount(byDay.get(d)))}`;

  // Of the days so far, with everything spent on them: rent day is the highest
  // day, whatever the colours leave out. Most months have a day without
  // spending, so the lowest is the lowest with any.
  const soFar = daysOf(period).filter(known);
  const all = (d: string) => (byDay.get(d)?.spent ?? 0) + (byDay.get(d)?.bills ?? 0);
  const everyday = (d: string) => byDay.get(d)?.spent ?? 0;
  const spentOn = soFar.filter((d) => all(d) > 0).sort((a, b) => all(b) - all(a));
  const ends: { name: string; day: string; value: number; bill?: string }[] = [];
  if (spentOn.length) {
    const [top, low] = [spentOn[0], spentOn[spentOn.length - 1]];
    ends.push({ name: 'Highest', day: top, value: all(top), bill: byDay.get(top)?.items.find((i) => i.bill)?.name });
    const topEveryday = spentOn.reduce((a, b) => (everyday(b) > everyday(a) ? b : a));
    if (byDay.get(top)?.bills && everyday(topEveryday) > 0) {
      ends.push({ name: 'Highest without monthly bills', day: topEveryday, value: everyday(topEveryday) });
    }
    if (low !== top) ends.push({ name: 'Lowest', day: low, value: all(low) });
  }
  const without = soFar.length - spentOn.length;

  const before = addDays(period.date_from, -1);
  const after = addDays(period.date_to, 1);
  const enter = (z: number, d: string) => { go(z, d); box.current?.focus(); };
  const outline = 'ring-2 ring-foreground ring-offset-1 ring-offset-card';

  const months = () => Array.from({ length: 12 }, (_, i) => `${year}-${String(i + 1).padStart(2, '0')}`).map((m) => (
    <button
      key={m} type="button" disabled={`${m}-01` > today} aria-label={write(`${m}-01`, { month: 'long', year: 'numeric' })}
      onClick={() => enter(MONTH, today.startsWith(m) ? today : `${m}-01`)}
      className="-m-1 self-start rounded-md p-1 text-left enabled:hover:bg-muted"
    >
      <span className="mb-1 block text-xs font-semibold">{write(`${m}-01`, { month: 'short' })}</span>
      <span className="grid grid-cols-7 gap-0.5">
        {daysOf(monthSpan(m)).map((d, i) => (
          <span
            key={d} title={known(d) ? label(d) : undefined}
            className={cn('h-[11px] rounded-[3px] @2xl:h-[18px]', !known(d) && 'bg-muted')}
            style={{ ...(known(d) && fill(d)), ...(!i && { gridColumnStart: weekday(d) + 1 }) }}
          />
        ))}
      </span>
    </button>
  ));

  const month = () => {
    const days = daysOf(period);
    const start = weekday(days[0]);
    const weeks = Math.ceil((start + days.length) / 7);
    return (
      <>
        {WEEKDAYS.map((w) => <span key={w} className="text-center text-xs text-muted-foreground">{w}</span>)}
        <span className="hidden text-right text-xs text-muted-foreground @2xl:block">Week</span>
        {days.map((d) => dayCell(d, Math.floor((start + number(d) - 1) / 7) + 2))}
        {Array.from({ length: weeks }, (_, i) => {
          const from = addDays(monday(days[0]), i * 7);
          const total = days.filter((d) => monday(d) === from).reduce((sum, d) => sum + amount(byDay.get(d)), 0);
          const day = from < days[0] ? days[0] : from;
          return (
            <button
              key={from} type="button" disabled={day > today} aria-label={`Week of ${write(from, { day: 'numeric', month: 'long' })}`}
              onClick={() => enter(WEEK, day)} style={{ gridColumnStart: 8, gridRowStart: i + 2 }}
              className="hidden rounded-md text-right text-sm text-muted-foreground tabular-nums enabled:hover:text-foreground enabled:hover:underline @2xl:block"
            >
              {total ? money(total) : day <= today ? '–' : ''}
            </button>
          );
        })}
      </>
    );
  };

  function dayCell(d: string, row: number) {
    const it = byDay.get(d);
    const bill = it?.items.find((i) => i.bill)?.name ?? due.get(d)?.name;
    const spent = amount(it);
    const shape = 'flex min-w-0 flex-col items-start justify-between overflow-hidden rounded-lg px-1.5 py-1 text-left @2xl:px-2.5 @2xl:py-1.5';
    const place = { gridColumnStart: weekday(d) + 1, gridRowStart: row };
    const inside = (
      <>
        <span className="flex min-w-0 max-w-full items-center gap-1.5 text-xs">
          <span className={cn(d === today && 'font-bold underline underline-offset-2')}>{number(d)}</span>
          {bill && <span className="hidden truncate opacity-75 @2xl:inline">{bill}</span>}
          {bill && <span className="size-1.5 shrink-0 rounded-full bg-current opacity-70 @2xl:hidden" />}
        </span>
        {(known(d) || it) && (
          <span className="text-xs font-semibold tabular-nums @2xl:text-sm">
            {spent ? <><span className="hidden @2xl:inline">{money(spent)}</span><span className="@2xl:hidden">{short(spent)}</span></> : '–'}
          </span>
        )}
      </>
    );
    if (!known(d) && !it) {
      return (
        <span
          key={d} className={cn(shape, 'border border-dashed text-muted-foreground')} style={place}
          title={due.has(d) ? `${bill}, ${money(due.get(d)!.amount)} expected` : undefined}
        >
          {inside}
        </span>
      );
    }
    return (
      <button
        key={d} type="button" aria-label={label(d)} aria-pressed={picked === d} onClick={() => onDay(d)}
        className={cn(shape, 'hover:brightness-95', !known(d) && 'border border-dashed', picked === d && outline)}
        style={{ ...place, ...(known(d) && fill(d)) }}
      >
        {inside}
      </button>
    );
  }

  const week = () => daysOf(period).map((d) => {
    const it = byDay.get(d);
    const there = known(d) || !!it;
    const more = (it?.items.length ?? 0) - ITEMS;
    return (
      <button
        key={d} type="button" disabled={!there} aria-label={label(d)} aria-pressed={picked === d} onClick={() => onDay(d)}
        style={known(d) ? fill(d) : undefined}
        className={cn(
          'flex min-w-0 items-center gap-2.5 overflow-hidden rounded-lg px-2.5 text-left text-xs enabled:hover:brightness-95',
          '@2xl:flex-col @2xl:items-stretch @2xl:gap-1.5 @2xl:p-2.5',
          !known(d) && 'border border-dashed text-muted-foreground', picked === d && outline,
        )}
      >
        <span className="shrink-0">{WEEKDAYS[weekday(d)]} {number(d)}</span>
        <span className="order-last ml-auto text-sm font-semibold tabular-nums @2xl:order-none @2xl:ml-0 @2xl:text-base">
          {there && (amount(it) ? money(amount(it)) : '–')}
        </span>
        <span className="min-w-0 truncate @2xl:hidden">{it?.items.map((i) => i.name).join(', ')}</span>
        {it?.items.slice(0, ITEMS).map((i, n) => (
          <span key={n} className="hidden min-w-0 @2xl:block">
            <span className="block truncate">{i.name}</span>
            <span className="opacity-75 tabular-nums">{money(i.amount)}{i.bill && ', bill'}</span>
          </span>
        ))}
        {more > 0 && <span className="hidden @2xl:block">and {more} more</span>}
      </button>
    );
  });

  const weekName = new Intl.DateTimeFormat(undefined, { day: 'numeric', month: 'short' })
    .formatRange(new Date(`${monday(at)}T00:00:00`), new Date(`${addDays(monday(at), 6)}T00:00:00`));
  const path = [
    { z: YEAR, name: year }, { z: MONTH, name: write(at, { month: 'long' }) }, { z: WEEK, name: weekName },
  ].slice(0, zoom + 1);

  return (
    <div className="@container">
      {title?.(period)}
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <div className="mr-auto flex flex-wrap items-center gap-1.5 text-sm" aria-live="polite">
          {path.map(({ z, name }) => (z === zoom
            ? <span key={z} className="font-semibold">{name}</span>
            : (
              <span key={z} className={cn('flex items-center gap-1.5 text-muted-foreground', z === YEAR && zoom === WEEK && 'hidden @2xl:flex')}>
                <button type="button" className="underline underline-offset-4 hover:text-foreground" onClick={() => go(z, at)}>{name}</button>
                <ChevronRight className="size-3.5" />
              </span>
            )))}
        </div>
        <div className="flex gap-2">
          <Button variant="outline" size="icon-sm" aria-label="Back" disabled={before < first} onClick={() => go(zoom, before)}><ChevronLeft /></Button>
          <Button variant="outline" size="icon-sm" aria-label="Forward" disabled={after > today} onClick={() => go(zoom, after)}><ChevronRight /></Button>
          <Button variant="outline" size="icon-sm" aria-label="Zoom out" disabled={zoom === YEAR} onClick={() => zoomBy(-1)}><Minus /></Button>
          <Button variant="outline" size="icon-sm" aria-label="Zoom in" disabled={zoom === WEEK} onClick={() => zoomBy(1)}><Plus /></Button>
        </div>
      </div>
      {error && <p className="mb-2 text-sm text-destructive">{(error as Error).message}</p>}
      {/* The same height at every zoom, so what is below doesn't jump. */}
      <div ref={box} tabIndex={-1} className="h-[440px] touch-pan-y overflow-hidden p-1 outline-none @2xl:h-[345px]">
        <div
          key={zoom}
          className={cn(
            'grid h-full animate-in duration-200 fade-in motion-reduce:animate-none', wentIn ? 'zoom-in-75' : 'zoom-in-110',
            zoom === YEAR && 'grid-cols-3 content-between gap-x-4 gap-y-2 @2xl:grid-cols-6 @2xl:gap-x-5',
            zoom === MONTH && 'auto-rows-fr grid-cols-7 grid-rows-[1.1rem] gap-1 @2xl:grid-cols-[repeat(7,minmax(0,1fr))_4.5rem] @2xl:gap-1.5',
            zoom === WEEK && 'grid-cols-1 gap-1.5 @2xl:grid-cols-7',
          )}
        >
          {[months, month, week][zoom]()}
        </div>
      </div>
      <div className="mt-3 flex min-h-5 flex-wrap items-baseline gap-x-5 gap-y-1 text-sm" role="group" aria-label="Highest and lowest day">
        {data && ends.map(({ name, day, value, bill }) => (
          <button key={name} type="button" onClick={() => onDay(day)} className="group/end text-left">
            <span className="text-muted-foreground">{name}</span>{' '}
            <span className="font-semibold tabular-nums">{money(value)}</span>{' '}
            <span className="underline underline-offset-2 group-hover/end:text-foreground">{write(day, { weekday: 'short', day: 'numeric', month: 'short' })}</span>
            {bill && <span className="text-muted-foreground">, with {bill}</span>}
          </button>
        ))}
        {data && soFar.length > 0 && (
          <span className="text-muted-foreground">
            {!spentOn.length ? 'No spending' : without ? `${without} day${without === 1 ? '' : 's'} without spending` : 'Spending every day'}
          </span>
        )}
      </div>
      <div className="mt-3 flex flex-wrap items-center gap-x-2.5 gap-y-2 text-xs text-muted-foreground">
        <span>Nothing</span>
        <span className="h-2.5 w-28 rounded-full" style={{ background: 'linear-gradient(90deg in oklab, var(--heat-low), var(--heat-usual), var(--heat-high))' }} />
        <span>{FULL}× a usual day or more{usual !== null && `. Yellow is a usual day, ${money(usual)}`}</span>
        <label className="ml-auto flex cursor-pointer items-center gap-2 text-foreground">
          <Checkbox checked={counted} disabled={onlyBills} onCheckedChange={(v) => setWithBills(v === true)} /> Count monthly bills
        </label>
      </div>
    </div>
  );
}
