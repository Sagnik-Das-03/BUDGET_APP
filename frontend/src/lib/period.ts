import { monthBounds, monthLabel, weekBounds, yearBounds } from './dates';
import type { PeriodValue, ResolvedPeriod } from '@/components/PeriodPicker';

/** The dates a Compare period covers, and what it's called; null until it's complete. */
export function resolvePeriod(v: PeriodValue): ResolvedPeriod | null {
  if (v.type === 'week' && v.week) {
    const b = weekBounds(v.week);
    return { label: `Week of ${b.date_from}`, ...b };
  }
  if (v.type === 'month' && v.month) {
    const b = monthBounds(v.month);
    // monthBounds() clips date_to to today for the current, still-in-progress
    // month (see its own docstring) - reflected in the label too, so "up to
    // today" is never silently mistaken for the full month's data.
    const [y, m] = v.month.split('-').map(Number);
    const naturalEnd = new Date(Date.UTC(y, m, 0)).toISOString().slice(0, 10);
    const label = b.date_to < naturalEnd ? `${monthLabel(v.month)} (to ${b.date_to})` : monthLabel(v.month);
    return { label, ...b };
  }
  if (v.type === 'year' && v.year) {
    return { label: v.year, ...yearBounds(v.year) };
  }
  if (v.type === 'custom' && v.from && v.to) {
    // A day-matched reference month (Compare.tsx's referenceMonthPeriod)
    // always starts on the 1st and stays within that one month - shown as
    // "<Month> (to <date>)", same convention as the current month's own
    // clipped label above, instead of a bare, less legible date range.
    const sameMonth = v.from.slice(0, 7) === v.to.slice(0, 7);
    const label = v.from.endsWith('-01') && sameMonth ? `${monthLabel(v.from.slice(0, 7))} (to ${v.to})` : `${v.from} → ${v.to}`;
    return { label, date_from: v.from, date_to: v.to };
  }
  return null;
}
