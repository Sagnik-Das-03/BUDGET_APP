// The minus goes before the symbol, and never in front of a rounded-off zero.
function rupees(v: number | null | undefined, options: Intl.NumberFormatOptions): string {
  const n = Number(v || 0);
  const digits = Math.abs(n).toLocaleString('en-IN', options);
  return (n < 0 && /[1-9]/.test(digits) ? '-₹' : '₹') + digits;
}

export function fmtMoney(v: number | null | undefined): string {
  return rupees(v, { maximumFractionDigits: 0 });
}

// Like fmtMoney, but keeps paise when the value actually has them (e.g. a
// transaction entered as 49.50) instead of always rounding to whole rupees -
// for per-transaction amounts, not aggregate totals, where rounding away a
// real entered value would misrepresent it rather than just tidy a sum.
export function fmtMoneyExact(v: number | null | undefined): string {
  return rupees(v, { minimumFractionDigits: 0, maximumFractionDigits: 2 });
}

export function fmtPct(v: number | null | undefined): string {
  return (Number(v || 0) * 100).toFixed(1) + '%';
}

// Like fmtMoney, with a + on gains too.
export function fmtMoneySigned(v: number | null | undefined): string {
  const n = Number(v || 0);
  return (n < 0 ? '-' : '+') + fmtMoney(Math.abs(n));
}
