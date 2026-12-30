import type { OccasionalPayment, RecurringPayment } from './types';

/** One payment on one day of the calendar. */
export interface DayEntry {
  key: string;
  name: string;
  amount: number;
  kind: RecurringPayment['kind'];
  /** paid: seen this month; late: its day has passed without it; expected: still to come. */
  state: 'paid' | 'late' | 'expected';
}

const iso = (y: number, m: number, d: number) => `${y}-${String(m + 1).padStart(2, '0')}-${String(d).padStart(2, '0')}`;
const daysIn = (y: number, m: number) => new Date(y, m + 1, 0).getDate();

/** `year`, `month` (0-11): each day of it with what repeats on it. Monthly
 *  payments sit on their usual day (the last day in a shorter month); those
 *  every few months on their next date and every 3 or 12 months after.
 *  `today` decides what is paid, late or still expected. */
export function calendarMonth(
  monthly: RecurringPayment[], occasional: OccasionalPayment[], year: number, month: number, today: string,
): Map<number, DayEntry[]> {
  const days = new Map<number, DayEntry[]>();
  const put = (day: number, e: DayEntry) => days.set(day, [...(days.get(day) ?? []), e]);
  const thisMonth = today.slice(0, 7) === iso(year, month, 1).slice(0, 7);
  const last = daysIn(year, month);
  for (const p of monthly) {
    const day = Math.min(p.day, last);
    if (thisMonth && p.status === 'paid' && p.last_date.slice(0, 7) === today.slice(0, 7)) {
      put(Number(p.last_date.slice(8)), { key: p.key, name: p.name, amount: p.amount, kind: p.kind, state: 'paid' });
    } else {
      put(day, { key: p.key, name: p.name, amount: p.amount, kind: p.kind, state: iso(year, month, day) < today ? 'late' : 'expected' });
    }
  }
  const first = iso(year, month, 1), end = iso(year, month, last);
  for (const o of occasional) {
    if (o.status === 'paid' && o.last_date >= first && o.last_date <= end) {
      put(Number(o.last_date.slice(8)), { key: o.key, name: o.name, amount: o.amount, kind: o.kind, state: 'paid' });
      continue;
    }
    // Its next date, then every `every` months after, until past this month.
    let [y, m, d] = o.next_date.split('-').map(Number);
    m -= 1;
    while (iso(y, m, 1) <= first) {
      if (y === year && m === month) {
        const day = Math.min(d, last);
        put(day, { key: o.key, name: o.name, amount: o.amount, kind: o.kind, state: iso(year, month, day) < today ? 'late' : 'expected' });
        break;
      }
      m += o.every;
      y += Math.floor(m / 12);
      m %= 12;
    }
  }
  return days;
}

/** A bill and what it costs in a year. */
export interface YearlyCost { key: string; name: string; category: string; yearly: number; share: number; every: 1 | 3 | 12 }

/** Every bill (not savings or income), monthly or every few months, by what it
 *  costs a year, most first, with its share of all of them. */
export function yearlyCosts(monthly: RecurringPayment[], occasional: OccasionalPayment[]): YearlyCost[] {
  const rows = [
    ...monthly.filter((p) => p.kind === 'bill').map((p) => ({ key: p.key, name: p.name, category: p.category, yearly: p.amount * 12, every: 1 as const })),
    ...occasional.filter((o) => o.kind === 'bill').map((o) => ({ key: o.key, name: o.name, category: o.category, yearly: o.amount * (12 / o.every), every: o.every })),
  ];
  const total = rows.reduce((t, r) => t + r.yearly, 0);
  return rows.map((r) => ({ ...r, share: total ? r.yearly / total : 0 })).sort((a, b) => b.yearly - a.yearly);
}
