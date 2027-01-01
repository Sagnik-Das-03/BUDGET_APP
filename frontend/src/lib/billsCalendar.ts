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

const MONTHS = ['january', 'february', 'march', 'april', 'may', 'june', 'july', 'august', 'september', 'october', 'november', 'december'];
const MONTH_WORD = /\b(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b/i;

/** The name a payment has in another month: "Paycheck November", paid in
 *  December, is "Paycheck December" in January. The first month name in it
 *  moves on by the months from `lastDate` to `year`/`month` (0-11), written
 *  as it was (Nov, NOVEMBER), and a year next to it moves with it. */
export function nameInMonth(name: string, lastDate: string, year: number, month: number): string {
  const ahead = (year * 12 + month) - (Number(lastDate.slice(0, 4)) * 12 + Number(lastDate.slice(5, 7)) - 1);
  const found = name.match(MONTH_WORD);
  if (!ahead || !found || found.index === undefined) return name;
  const word = found[0];
  const from = MONTHS.findIndex((m) => m.startsWith(word.toLowerCase().slice(0, 3)));
  const moved = from + ahead;
  const full = MONTHS[((moved % 12) + 12) % 12];
  // Written out stays written out; short stays short (Sept is September's).
  const short = word.toLowerCase() !== MONTHS[from];
  let next = !short ? full : full === 'september' && word.length === 4 ? 'sept' : full.slice(0, 3);
  if (word.length > 1 && word === word.toUpperCase()) next = next.toUpperCase();
  else if (word[0] === word[0].toUpperCase()) next = next[0].toUpperCase() + next.slice(1);
  const before = name.slice(0, found.index), after = name.slice(found.index + word.length);
  // A year right after it ("Nov 2026", "November, 2026") or right before it ("2026 Nov").
  const years = Math.floor(moved / 12);
  const shiftYear = (y: string) => String(Number(y) + years);
  const yearAfter = after.match(/^(\W{0,2})((?:19|20)\d\d)\b/);
  if (yearAfter) return before + next + yearAfter[1] + shiftYear(yearAfter[2]) + after.slice(yearAfter[0].length);
  const yearBefore = before.match(/\b((?:19|20)\d\d)(\W{0,2})$/);
  if (yearBefore) return before.slice(0, before.length - yearBefore[0].length) + shiftYear(yearBefore[1]) + yearBefore[2] + next + after;
  return before + next + after;
}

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
      put(day, { key: p.key, name: nameInMonth(p.name, p.last_date, year, month), amount: p.amount, kind: p.kind, state: iso(year, month, day) < today ? 'late' : 'expected' });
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
        put(day, { key: o.key, name: nameInMonth(o.name, o.last_date, year, month), amount: o.amount, kind: o.kind, state: iso(year, month, day) < today ? 'late' : 'expected' });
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

/** A missing paycheck offered this month (Transactions), named for this month the
 *  way the calendar names it: "Paycheck November", last paid in December, is
 *  offered in January as "Paycheck December", not under last month's name. */
export function namedForThisMonth<T extends { description: string; last_date: string }>(item: T, today: string): T {
  const description = nameInMonth(item.description, item.last_date, Number(today.slice(0, 4)), Number(today.slice(5, 7)) - 1);
  return description === item.description ? item : { ...item, description };
}
