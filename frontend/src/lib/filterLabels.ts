import { fmtMoneyExact } from './format';
import type { AmountRange } from '@/components/AmountFilter';
import type { When } from '@/components/WhenFilter';

/** What a filter button says when it's set (Transactions). */
const write = (iso: string, o: Intl.DateTimeFormatOptions) => new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, o);
const day = (iso: string) => write(iso, { day: 'numeric', month: 'short', year: 'numeric' });

export function describeAmount({ min, max }: AmountRange): string {
  if (min && max) return min === max ? fmtMoneyExact(Number(min)) : `${fmtMoneyExact(Number(min))} – ${fmtMoneyExact(Number(max))}`;
  if (min) return `${fmtMoneyExact(Number(min))} or more`;
  return max ? `Up to ${fmtMoneyExact(Number(max))}` : 'Amount';
}

export function describeWhen({ year, month, from, to }: When): string {
  if (from && to) return from === to ? day(from) : `${day(from)} – ${day(to)}`;
  if (from || to) return from ? `From ${day(from)}` : `Until ${day(to)}`;
  if (month) {
    const name = write(`2026-${month.padStart(2, '0')}-01`, { month: 'long' });
    return year ? `${name} ${year}` : `Every ${name}`;
  }
  return year || 'All time';
}
