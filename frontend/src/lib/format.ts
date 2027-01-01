import type { Currency, KpiFormat } from './types';
import { MASK, numbersHidden } from './numbers';

// The open profile's currency (Settings). Set by App before anything below it
// renders, so most amounts stay a plain function call. Pages that list other
// profiles too pass that profile's own.
let shown: Currency = { code: 'INR', symbol: '₹', grouping: 'en-IN' };

export function showCurrency(currency: Currency) {
  shown = currency;
}

/** How digits are grouped: as the currency does, or always one way (Settings). */
export type NumberStyle = 'currency' | 'en-IN' | 'en-US';
const STYLE_KEY = 'budget_tracker.numberStyle'; // of this browser, like the theme
const style: NumberStyle = (() => {
  const saved = localStorage.getItem(STYLE_KEY);
  return saved === 'en-IN' || saved === 'en-US' ? saved : 'currency';
})();

export const numberStyle = () => style;

/** Every amount on the page changes, so it loads again. */
export function setNumberStyle(next: NumberStyle) {
  localStorage.setItem(STYLE_KEY, next);
  location.reload();
}

const groupingOf = (currency: Currency) => (style === 'currency' ? currency.grouping : style);

export function currencySymbol(): string {
  return shown.symbol.trim();
}

// The minus goes before the symbol, and never in front of a rounded-off zero.
function money(v: number | null | undefined, options: Intl.NumberFormatOptions, currency?: Currency | null): string {
  if (numbersHidden()) return MASK;
  const used = currency ?? shown;
  const n = Number(v || 0);
  const digits = Math.abs(n).toLocaleString(groupingOf(used), options);
  return (n < 0 && /[1-9]/.test(digits) ? '-' : '') + used.symbol + digits;
}

export function fmtMoney(v: number | null | undefined, currency?: Currency | null): string {
  return money(v, { maximumFractionDigits: 0 }, currency);
}

const STEPS: [number, string][] = [[1e9, 'B'], [1e6, 'M'], [1e3, 'k']];
const INDIAN_STEPS: [number, string][] = [[1e7, 'Cr'], [1e5, 'L'], [1e3, 'k']];

/** Rounded, for a chart's axis: ₹1.5L, $20k. */
/** For chart axes: nothing at all while numbers are hidden. */
export function fmtMoneyShort(v: number): string {
  if (numbersHidden()) return '';
  const [size, unit] = (groupingOf(shown) === 'en-IN' ? INDIAN_STEPS : STEPS).find(([s]) => Math.abs(v) >= s) ?? [1, ''];
  return money(v / size, { maximumFractionDigits: 1 }) + unit;
}

// Like fmtMoney, but keeps the decimals when the value actually has them (e.g. a
// transaction entered as 49.50) instead of always rounding to whole numbers -
// for per-transaction amounts, not aggregate totals, where rounding away a
// real entered value would misrepresent it rather than just tidy a sum.
/** To the paisa: ₹5,000 stays whole, ₹406.5 shows as ₹406.50, so a column of amounts lines up. */
export function fmtMoneyExact(v: number | null | undefined, currency?: Currency | null): string {
  const whole = Number.isInteger(Math.round(Number(v || 0) * 100) / 100);
  return money(v, { minimumFractionDigits: whole ? 0 : 2, maximumFractionDigits: 2 }, currency);
}

/** A time, with its day unless that is today. */
export function fmtWhen(iso: string): string {
  const at = new Date(iso);
  const time = at.toLocaleTimeString();
  return at.toDateString() === new Date().toDateString()
    ? time
    : `${at.toLocaleDateString(undefined, { day: 'numeric', month: 'short' })}, ${time}`;
}

export function fmtPct(v: number | null | undefined): string {
  return (Number(v || 0) * 100).toFixed(1) + '%';
}

export function fmtKpi(v: number | null, format: KpiFormat): string {
  if (v === null) return '—';
  return format === 'money' ? fmtMoney(v) : fmtPct(v);
}

// Like fmtMoney, with a + on gains too.
export function fmtMoneySigned(v: number | null | undefined): string {
  const n = Number(v || 0);
  return (n < 0 ? '-' : '+') + fmtMoney(Math.abs(n));
}

export const sheetUrl = (id: string) => `https://docs.google.com/spreadsheets/d/${encodeURIComponent(id)}/edit`;
