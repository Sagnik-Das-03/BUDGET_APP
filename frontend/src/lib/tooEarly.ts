import { FY_START_MONTH, todayValue, weekday } from './dates';
import type { RangeKey } from './types';

/** How many days a period has run, today included: a comparison or a share of
 * a goal means little on its first days (on 1 January a whole month's salary
 * against one day of spending is "510% of your goal"). */
export const EARLY_DAYS = 3;

export function daysSoFar(range: RangeKey, today: string = todayValue()): number | null {
  const [y, m, d] = today.split('-').map(Number);
  const since = (year: number, month: number) => Math.round((Date.UTC(y, m - 1, d) - Date.UTC(year, month - 1, 1)) / 86_400_000) + 1;
  switch (range) {
    case 'this_week': return weekday(today) + 1;
    case 'this_month': return d;
    case 'this_year': return since(y, 1);
    case 'this_fy': return since(m >= FY_START_MONTH ? y : y - 1, FY_START_MONTH);
    default: return null;  // all time, a custom span: nothing to wait for
  }
}

/** Too early in the period to compare it, or to say how far a goal is met. */
export function tooEarly(range: RangeKey, today?: string): boolean {
  const days = daysSoFar(range, today);
  return days !== null && days <= EARLY_DAYS;
}
