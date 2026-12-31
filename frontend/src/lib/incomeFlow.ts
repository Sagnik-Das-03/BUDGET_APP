import type { MonthlyBreakdownRow } from './types';

/** "Where income went" (components/IncomeFlowChart.tsx): each month's income,
 *  split into what was spent, invested, saved, set aside in a group of your
 *  own, and what was left. The chart's views and its table read these. */
export type PartKey = 'spent' | 'invested' | 'saved' | 'other' | 'left';
export interface Part { key: PartKey; name: string }

export const PARTS: Part[] = [
  { key: 'spent', name: 'Spent' },
  { key: 'invested', name: 'Invested' },
  { key: 'saved', name: 'Saved' },
  { key: 'other', name: 'Set aside, own groups' },
  { key: 'left', name: 'Left' },
];

export interface FlowMonth {
  period_key: string;
  income: number;
  spent: number;
  invested: number;
  saved: number;
  other: number;
  /** Below 0: more went out than came in. */
  left: number;
}

export function flowMonths(rows: MonthlyBreakdownRow[]): FlowMonth[] {
  return rows.map((r) => {
    const other = r.other ?? 0;
    return {
      period_key: r.period_key, income: r.income, spent: r.expenses, invested: r.sip, saved: r.cash_savings, other,
      left: r.income - r.expenses - r.sip - r.cash_savings - other,
    };
  });
}

/** The parts worth showing: "own groups" only when one was used. */
export function partsShown(months: FlowMonth[]): Part[] {
  return PARTS.filter((p) => p.key !== 'other' || months.some((m) => m.other > 0));
}

/** A part's share of that month's income; null without income. "Left" never
 *  goes below 0 here: an overspent month's other parts add up to over 100%. */
export function share(m: FlowMonth, key: PartKey): number | null {
  if (m.income <= 0) return null;
  return (key === 'left' ? Math.max(m.left, 0) : m[key]) / m.income;
}

/** Each figure's monthly average, for the table's last row. */
export function averages(months: FlowMonth[]): Omit<FlowMonth, 'period_key'> | null {
  if (!months.length) return null;
  const avg = (key: keyof Omit<FlowMonth, 'period_key'>) => months.reduce((sum, m) => sum + m[key], 0) / months.length;
  return { income: avg('income'), spent: avg('spent'), invested: avg('invested'), saved: avg('saved'), other: avg('other'), left: avg('left') };
}

/** Saved, invested and set aside together, as a share of income. */
export function setAsideShare(m: Omit<FlowMonth, 'period_key'>): number | null {
  return m.income > 0 ? (m.saved + m.invested + m.other) / m.income : null;
}
