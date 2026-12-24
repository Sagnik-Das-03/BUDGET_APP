import { useSyncExternalStore } from 'react';
import { FY_START_MONTH, fyLabel } from './dates';

/** Whether charts count years January to December or as financial years (April
 * to March), on every chart at once. Remembered on this device, whichever
 * profile is open. */

const KEY = 'shared:charts.financialYear';
const listeners = new Set<() => void>();

function read(): boolean {
  try {
    return localStorage.getItem(KEY) === 'true';
  } catch {
    return false;
  }
}

let financial = read();

export function setFinancialYear(value: boolean) {
  financial = value;
  try {
    localStorage.setItem(KEY, String(value));
  } catch {
    /* still applies until the page is reloaded */
  }
  listeners.forEach((l) => l());
}

export function useFinancialYear(): boolean {
  return useSyncExternalStore((l) => { listeners.add(l); return () => listeners.delete(l); }, () => financial);
}

/** The year a "YYYY-MM" month counts in, as "YYYY": the financial year by the year it starts in. */
export const yearOf = (month: string, fy: boolean) =>
  fy && Number(month.slice(5, 7)) < FY_START_MONTH ? String(Number(month.slice(0, 4)) - 1) : month.slice(0, 4);

/** The first and last month of a year from yearOf(). */
export const yearMonths = (year: string, fy: boolean): [string, string] =>
  fy ? [`${year}-04`, `${Number(year) + 1}-03`] : [`${year}-01`, `${year}-12`];

/** "2026" or "FY 2026-27". */
export const yearName = (year: string, fy: boolean) => (fy ? fyLabel(`${year}-04-01`) : year);
