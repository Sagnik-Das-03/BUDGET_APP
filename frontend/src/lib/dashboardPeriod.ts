import type { MapFocus } from '../components/SpendingMap';

export type DrillKind = 'month' | 'quarter' | 'year' | null;

/** What the Dashboard's own-navigation charts and month-only figures do for
 * the picked period: the day map and the month bars go to it; budgets exist
 * per month, so a period without today (`past`) leaves them out. "Needs
 * attention" and the savings goal are about this month only, so they show
 * only while this month (or this week) is what's on screen (`monthly`).
 * `today`: YYYY-MM-DD. */
export function periodFollowers({ range, drill, month, quarter, year, bounds, today }: {
  range: string;
  drill: DrillKind;
  month: string | null;
  quarter: string | null;
  year: string | null;
  bounds: { date_from?: string; date_to?: string } | undefined;
  today: string;
}): { past: boolean; monthly: boolean; map: MapFocus | null; months: string | null } {
  const monthly = drill === 'month' ? month === today.slice(0, 7) : !drill && (range === 'this_month' || range === 'this_week');
  const past = !!bounds?.date_from && !!bounds.date_to && !(bounds.date_from <= today && today <= bounds.date_to);
  const map: MapFocus | null = drill === 'month' ? { zoom: 'month', at: `${month}-01` }
    : drill === 'quarter' ? { zoom: 'month', at: `${quarter}-01` }
    : drill === 'year' ? { zoom: 'year', at: `${year}-01-01` }
    : null;
  const months = drill === 'month' ? month : drill === 'quarter' ? quarter : drill === 'year' ? `${year}-12` : null;
  return { past, monthly, map, months };
}
