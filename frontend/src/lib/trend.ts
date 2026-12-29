import { quarterLabel, quartersFrom, shiftMonthValue } from './dates';
import type { TrendRow } from './types';

export type Point = { label: string; income: number | null; expenses: number | null; net: number | null };

/** The year's months added up into its four quarters; a quarter not reached yet stays empty. */
export function byQuarter(rows: TrendRow[], start: string, fy: boolean): Point[] {
  return quartersFrom(start).map((first) => {
    const months = new Set([0, 1, 2].map((n) => shiftMonthValue(first, n)));
    const inside = rows.filter((r) => r.period_key && months.has(r.period_key));
    const sum = (k: 'income' | 'expenses' | 'net') =>
      inside.length ? Math.round(inside.reduce((total, r) => total + r[k], 0) * 100) / 100 : null;
    return { label: quarterLabel(first, fy), income: sum('income'), expenses: sum('expenses'), net: sum('net') };
  });
}
